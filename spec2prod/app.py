"""HTTP API and static dashboard."""
import hashlib
import json
import os
import re
import secrets
import shutil
import time
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlencode, urlsplit

import httpx
from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.gzip import GZipMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import admin, claude, config, github, messages, pipeline, policies, product, providers, sandbox, specgen, store
from .pdf import SpecError

WEB = Path(__file__).parent / "web"  # inside a built package
if not WEB.is_dir():
    WEB = Path(__file__).parent.parent / "web/out"  # in a checkout, after `npm run build`
# The same pages as in web/components/router.ts. Also the only places a login may return to.
DASHBOARD = re.compile(r"/app(/(messages|policies|connections|memory|usage|guide|account|integrations(/[0-9a-f]{1,32})?)?)?/?")
PORTAL = re.compile(r"/admin(/(people|integrations|controls|system)?)?/?")
HOST = urlsplit(config.PUBLIC_URL).hostname


@asynccontextmanager
async def lifespan(_):
    pipeline.resume_interrupted()
    yield


app = FastAPI(title="Spec2Prod", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
# Together these stop other websites, including DNS rebinding tricks, from using a server on the user's own machine.
app.add_middleware(TrustedHostMiddleware, allowed_hosts=[HOST] if config.CLOUD else ["localhost", "127.0.0.1"])


app.add_middleware(GZipMiddleware, minimum_size=1000)


@app.middleware("http")
async def same_origin(request: Request, call_next):
    origin = request.headers.get("origin")
    if request.method not in ("GET", "HEAD") and origin and urlsplit(origin).netloc != request.headers.get("host"):
        return JSONResponse({"detail": "Requests from other sites are not allowed."}, 403)
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "same-origin"
    if request.url.path.startswith("/_next/static/") and response.status_code == 200:
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable"  # these names change with their contents
    elif "text/html" in response.headers.get("content-type", ""):
        response.headers["Cache-Control"] = "no-cache"  # so an update shows at once
    return response


@app.exception_handler(SpecError)
async def spec_error(_, error):
    return JSONResponse({"detail": str(error)}, 400)


# --- who is asking ----------------------------------------------------------

def _hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def current(request: Request):
    """The signed-in user's id, or None. On a personal computer there is one user and no sign-in."""
    if not config.CLOUD:
        return "local"
    s = store.get("session", "", _hash(request.cookies.get("s2p", "")))
    if not s or s.get("admin") or s["until"] < time.time() or (store.get("user", s["user"], s["user"]) or {}).get("blocked"):
        return None
    return s["user"]


def user(request: Request) -> str:
    who = current(request)
    if not who:
        raise HTTPException(401, "Sign in first.")
    return who


def the_run(run_id: str, owner: str = Depends(user)):
    run = store.get("run", owner, run_id)
    if not run:
        raise HTTPException(404, "No such integration.")
    return run


@app.get("/api/state")
def state(request: Request):
    owner = current(request)
    base = {"mode": "cloud" if config.CLOUD else "local", "signed_in": bool(owner), "sign_in_with": {p: bool(config.oauth(p)) for p in ("github", "google", "slack")},
            "notice": store.site()["notice"], "samples": list(specgen.SAMPLES), "sandbox": bool(sandbox.kind()),
            "github_app": bool(config.GITHUB_APP)}
    if not owner:
        return base
    who = store.get("user", owner, owner) or {"name": "This computer", "login": "", "avatar": ""}
    c = claude.client(owner)
    models, linked = providers.choice(owner)["models"], store.connections(owner)
    ai = [{"id": p, "name": providers.PROVIDERS[p][0], "keys": providers.PROVIDERS[p][2], "connected": p in linked, "ready": p in linked and (p == "claude" or p in models),
           "model": claude.MODEL if p == "claude" else models.get(p, "")} for p in providers.available()]
    engine, name = claude.engine(c)
    return base | {"admin": admin.is_admin(owner), "user": who, "engine": engine, "engine_name": name, "engine_model": claude.MODEL if engine == "claude" else getattr(c, "model", ""), "ai": ai, "connections": store.connections(owner), "settings": store.settings(owner)}


def _limit(kind, field, owner, most, what):
    """The cloud version may run on the host's own Claude key, so each user gets a daily limit."""
    since = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
    if config.CLOUD and sum(d[field] > since for d in store.find(kind, owner)) >= most:
        raise SpecError(f"You have reached today's limit of {most} {what}.")


# --- runs -------------------------------------------------------------------

def _summary(r):
    last = r["attempts"][-1] if r["attempts"] else None
    return {k: r[k] for k in ("id", "name", "status", "stage", "gate", "engine", "created", "updated", "pr_url", "error", "repo")} | {
        "attempts": [{k: a[k] for k in ("at", "passed", "failed")} for a in r["attempts"]], "passed": last["passed"] if last else 0,
        "total": last["passed"] + last["failed"] if last else 0, "fixes": len(r["patches"]),
        "previous_name": r.get("previous_name", ""), "changes": len(r.get("changes", [])),
        "integrate": bool(r.get("integrate")), "auto": bool(r.get("auto")),
        "signed": sum(c["status"] == "pass" for c in r["checklist"]), "items": len(r["checklist"])}


@app.get("/api/runs")
def runs(owner: str = Depends(user)):
    return [_summary(r) for r in reversed(store.find("run", owner))]


def _may_start(owner):
    site = store.site()
    if site["paused"]:
        raise SpecError("New integrations are paused for now. Existing ones keep working.")
    _limit("run", "created", owner, site["runs_per_day"], "integrations")


def _pdf(file):
    data = file.file.read(config.MAX_PDF + 1)
    if len(data) > config.MAX_PDF:
        raise SpecError("This PDF is larger than 20 MB.")
    if not data.startswith(b"%PDF"):
        raise SpecError("Upload the spec as a PDF.")
    return data, Path(file.filename or "spec.pdf").stem[:80]


@app.post("/api/runs")
def new_run(owner: str = Depends(user), file: UploadFile | None = File(None), sample: str = Form(""), contact_email: str = Form(""), repo: str = Form(""),
            integrate: bool = Form(False), auto: bool = Form(False), request: str = Form("")):
    if contact_email and not messages.valid_email(contact_email):
        raise SpecError("Enter a valid email address for the provider, or leave it empty.")
    _may_start(owner)
    if sample in specgen.SAMPLES:
        data, name = specgen.SAMPLES[sample](), sample
    elif file:
        data, name = _pdf(file)
    else:
        raise SpecError("Choose a PDF or one of the samples.")
    if integrate:
        if not claude.client(owner):
            raise SpecError("Changing your product needs an AI provider. Connect one in Connections first.")
        github.check_push(owner, repo.strip())
    return _summary(pipeline.create(owner, name, data, contact_email.strip(), repo.strip(), integrate=integrate, auto=auto, request=request.strip()[:4000]))


@app.get("/api/runs/{run_id}")
def run_detail(run: dict = Depends(the_run)):
    o, i = run["owner"], run["id"]
    cases = pipeline.workspace(i) / "uat/cases.json"
    m = run["model"]
    return {"previous": "", "previous_name": "", "changes": [], "carried": {}, "code_changes": [], "product": None, "request": ""} | run | {"summary": _summary(run), "policies": policies.view(run), "has_next_sample": bool(m and specgen.next_version(m["provider"], m["version"])), "events": store.find("event", o, i), "chat": store.find("chat", o, i), "messages": store.find("message", o, i),
                  "cases": json.loads(cases.read_text()) if cases.exists() else []}


@app.post("/api/runs/{run_id}/versions")
def new_version(run: dict = Depends(the_run), file: UploadFile | None = File(None)):
    """Start again from a later version of the same spec, keeping what still applies. Without a file, uses the sample's next version."""
    if run["status"] == "running" or not run["attempts"]:
        raise SpecError("Finish testing this version first.")
    _may_start(run["owner"])
    later = specgen.next_version(run["model"]["provider"], run["model"]["version"])
    if file:
        data, name = _pdf(file)
    elif later:
        data, name = later(), run["name"]
    else:
        raise SpecError("Choose the new version's PDF.")
    return _summary(pipeline.create(run["owner"], name, data, run["contact_email"], run["repo"], run["id"], bool(run.get("integrate")), bool(run.get("auto")), run.get("request", "")))


@app.delete("/api/runs/{run_id}")
def delete_run(run: dict = Depends(the_run)):
    return _remove(run)


def _remove(run):
    if run["status"] == "running":
        raise SpecError("Wait for this step to finish before deleting.")
    for kind in ("event", "chat", "message", "policy"):
        store.delete(kind, run["owner"], parent=run["id"])
    store.delete("run", run["owner"], run["id"])
    shutil.rmtree(pipeline.workspace(run["id"]), ignore_errors=True)
    return {"ok": True}


class Approve(BaseModel):
    gate: str
    answers: dict[str, str] = {}


@app.post("/api/runs/{run_id}/approve")
def approve(body: Approve, run: dict = Depends(the_run)):
    return _summary(pipeline.approve(run["owner"], run["id"], body.gate, body.answers))


class Retry(BaseModel):
    repo: str = ""


@app.post("/api/runs/{run_id}/retry")
def retry(body: Retry, run: dict = Depends(the_run)):
    return _summary(pipeline.retry(run["owner"], run["id"], body.repo.strip()))


class Revise(BaseModel):
    note: str


@app.post("/api/runs/{run_id}/revise")
def revise(body: Revise, run: dict = Depends(the_run)):
    if not body.note.strip():
        raise SpecError("Say what to change first.")
    _limit("chat", "at", run["owner"], store.site()["runs_per_day"] * 20, "chat messages")
    return _summary(pipeline.revise(run["owner"], run["id"], body.note.strip()[:4000]))


@app.get("/api/runs/{run_id}/pull")
def pull(run: dict = Depends(the_run)):
    if not run["pr_url"]:
        raise SpecError("There is no pull request yet.")
    return github.pull(run["owner"], run["pr_url"])


@app.post("/api/runs/{run_id}/fix-checks")
def fix_checks(run: dict = Depends(the_run)):
    return _summary(pipeline.fix_checks(run["owner"], run["id"]))


@app.post("/api/runs/{run_id}/ask-provider")
def ask_provider(run: dict = Depends(the_run)):
    if not (run["model"] and run["model"]["questions"]):
        raise SpecError("There are no questions to ask.")
    return pipeline.ask_provider(run["owner"], run["id"])


class Chat(BaseModel):
    text: str


@app.post("/api/runs/{run_id}/chat")
def chat(body: Chat, run: dict = Depends(the_run)):
    if not body.text.strip():
        raise SpecError("Type a message first.")
    _limit("chat", "at", run["owner"], store.site()["runs_per_day"] * 20, "chat messages")
    return pipeline.chat(run, body.text.strip()[:4000])


HIDDEN = {"spec.json", ".mock", product.COPY, product.INFO}


@app.get("/api/policies")
def all_policies(owner: str = Depends(user)):
    """Every integration with its rules counted, for the Policies page."""
    out = []
    for r in reversed(store.find("run", owner)):
        if v := policies.view(r):
            out.append({"id": r["id"], "name": r["name"], **{k: v[k] for k in ("country", "kinds", "status")}, **{k: sum(i["mention"] == k for i in v["items"]) for k in policies.MENTIONS}})
    return out


class Country(BaseModel):
    country: str = Field(max_length=60)


@app.post("/api/runs/{run_id}/policies")
def find_policies(body: Country, run: dict = Depends(the_run)):
    """Look again, for this country."""
    if not run["model"]:
        raise SpecError("Policies appear once the agent has read the spec.")
    policies.search(run, body.country)
    return policies.view(run)


@app.get("/api/runs/{run_id}/files")
def files(run: dict = Depends(the_run)):
    ws = pipeline.workspace(run["id"])
    return sorted(str(p.relative_to(ws)) for p in ws.rglob("*") if p.is_file() and p.relative_to(ws).parts[0] not in HIDDEN and "__pycache__" not in p.parts)


@app.get("/api/runs/{run_id}/file")
def file(path: str, download: bool = False, run: dict = Depends(the_run)):
    try:
        full = claude.safe_path(pipeline.workspace(run["id"]), path)
    except ValueError:
        raise HTTPException(404, "No such file.") from None
    if path == "spec.pdf" and not download:
        return FileResponse(full, media_type="application/pdf")
    # Generated files are always plain text or a download, so nothing in them can run in the browser.
    return FileResponse(full, filename=full.name) if download else FileResponse(full, media_type="text/plain; charset=utf-8")


# --- messages ---------------------------------------------------------------

@app.get("/api/messages")
def all_messages(owner: str = Depends(user)):
    return list(reversed(store.find("message", owner)))


class Edit(BaseModel):
    to: str
    subject: str
    body: str


@app.put("/api/messages/{message_id}")
def edit_message(message_id: str, body: Edit, owner: str = Depends(user)):
    if body.to and not messages.valid_email(body.to):
        raise SpecError("Enter a valid email address.")

    def go(m):
        if m["status"] not in ("draft", "failed") or m["channel"] != "email":
            return False
        m.update(body.model_dump())

    if not (m := store.change("message", owner, message_id, go)):
        raise SpecError("This message can no longer be edited.")
    return m


@app.post("/api/messages/{message_id}/send")
def send_message(message_id: str, owner: str = Depends(user)):
    if not (m := messages.send(owner, message_id)):
        raise SpecError("This message was already sent.")
    return m


# --- connections, settings, memory ------------------------------------------

class Connect(BaseModel):
    preset: str = ""
    user: str = ""
    secret: str
    host: str = ""
    port: int = 465


@app.post("/api/connections/{kind}")
def connect(kind: str, body: Connect, owner: str = Depends(user)):
    secret = body.secret.strip()
    if not secret and kind != "custom":
        raise SpecError("Fill in every field.")
    if kind == "email":
        messages.connect_smtp(owner, body.preset, body.user.strip(), secret, body.host.strip(), body.port)
    elif kind == "slack":
        messages.connect_slack(owner, secret)
    elif kind == "claude":
        claude.connect(owner, secret)
        providers.use(owner, "claude", "")
    elif kind in providers.available():
        providers.connect(owner, kind, secret, body.host)
    elif kind == "github" and not config.CLOUD:
        github.connect_token(owner, secret)
    else:
        raise HTTPException(404, "Unknown connection.")
    return store.connections(owner)


@app.delete("/api/connections/{kind}")
def disconnect(kind: str, owner: str = Depends(user)):
    store.delete("connection", owner, f"{owner}:{kind}")
    if kind in providers.PROVIDERS:
        providers.forget(owner, kind)
    return store.connections(owner)


@app.get("/api/ai/{provider}/models")
def ai_models(provider: str, owner: str = Depends(user)):
    if not (c := providers.client(owner, provider, "-")):
        raise HTTPException(404, "Connect this provider first.")
    return c.models()


class UseAI(BaseModel):
    provider: str
    model: str = ""


@app.put("/api/ai")
def use_ai(body: UseAI, owner: str = Depends(user)):
    if body.provider not in providers.available() or (body.provider == "claude" and not store.connection(owner, "claude")):
        raise SpecError("Connect this provider first.")
    providers.use(owner, body.provider, body.model)
    return providers.choice(owner)


class Settings(BaseModel):
    provider_email: str
    team_updates: bool
    team_email: str


@app.put("/api/settings")
def save_settings(body: Settings, owner: str = Depends(user)):
    if body.provider_email not in ("ask", "auto"):
        raise SpecError("Choose how provider emails are sent.")
    if body.team_email and not messages.valid_email(body.team_email):
        raise SpecError("Enter a valid team email address.")
    return store.put("settings", owner, body.model_dump(), owner)


@app.get("/api/memory")
def memory(owner: str = Depends(user)):
    return store.find("memory", owner)


@app.delete("/api/memory/{memory_id}")
def forget(memory_id: str, owner: str = Depends(user)):
    store.delete("memory", owner, memory_id)
    return {"ok": True}


@app.get("/api/usage")
def usage(owner: str = Depends(user)):
    calls, tasks = store.find("usage", owner), {}
    for c in calls:
        t = tasks.setdefault((c.get("provider", "claude"), c.get("model", claude.MODEL), c["task"]), {"calls": 0, "input": 0, "output": 0})
        t["calls"] += 1
        t["input"] += c["input"]
        t["output"] += c["output"]
    sent = [m for m in store.find("message", owner) if m["status"] == "sent"]
    rows = [_summary(r) | {"messages": sum(m["run"] == r["id"] for m in sent)} for r in reversed(store.find("run", owner))]
    since = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
    return {"runs": rows, "ai": [{"provider": providers.PROVIDERS[p][0], "model": m, "task": t} | v for (p, m, t), v in tasks.items()], "messages": len(sent), "today": sum(r["created"] > since for r in rows), "limit": store.site()["runs_per_day"] if config.CLOUD else None}


@app.get("/api/github/repos")
def repos(owner: str = Depends(user)):
    return github.repos(owner)


# --- sign-in ----------------------------------------------------------------

AUTHORIZE = {
    "github": ("https://github.com/login/oauth/authorize", {}),
    "google": ("https://accounts.google.com/o/oauth2/v2/auth", {"response_type": "code", "scope": "openid email https://www.googleapis.com/auth/gmail.send", "access_type": "offline", "prompt": "consent"}),
    "slack": ("https://slack.com/oauth/v2/authorize", {"scope": "incoming-webhook"}),
}


@app.get("/auth/{provider}/start")
def auth_start(provider: str, request: Request, next: str = "", switch: bool = False):
    pair = config.oauth(provider) if provider in AUTHORIZE else None
    if not pair:
        raise HTTPException(404, "This sign-in is not set up.")
    if provider != "github":
        user(request)
    nonce = secrets.token_urlsafe(24)
    url, extra = AUTHORIZE[provider]
    if provider == "github" and switch:
        extra = {"prompt": "select_account"}
    r = RedirectResponse(f"{url}?{urlencode({'client_id': pair[0], 'redirect_uri': _callback(provider), 'state': nonce, **extra})}", 303)
    _cookie(r, "s2p_state", nonce, 600)
    _cookie(r, "s2p_next", next if DASHBOARD.fullmatch(next) else "", 600)
    return r


@app.get("/auth/github/install")
def install(owner: str = Depends(user)):
    """Where the user picks which repos the GitHub App may use."""
    if not config.GITHUB_APP:
        raise HTTPException(404, "This is not set up.")
    nonce = secrets.token_urlsafe(24)
    r = RedirectResponse(f"https://github.com/apps/{config.GITHUB_APP}/installations/new?{urlencode({'state': nonce})}", 303)
    _cookie(r, "s2p_state", nonce, 600)
    _cookie(r, "s2p_next", "", 600)
    return r


def _problem(request, why):
    return RedirectResponse(f"/app/connections?error={why}" if current(request) else f"/login/?error={why}", 303)


def _callback(provider):
    return f"{config.PUBLIC_URL}/auth/{provider}/callback"


def _cookie(response, name, value, age):
    response.set_cookie(name, value, max_age=age, httponly=True, samesite="lax", secure=config.PUBLIC_URL.startswith("https://"))


@app.get("/auth/{provider}/callback")
def auth_callback(provider: str, request: Request, code: str = "", state: str = ""):
    pair = config.oauth(provider) if provider in AUTHORIZE else None
    if "setup_action" in request.query_params and not request.cookies.get("s2p_state"):
        return RedirectResponse("/app/", 303)  # repos were changed on GitHub's own page, so there is no sign-in to finish
    if not pair or not code or not secrets.compare_digest(state, request.cookies.get("s2p_state") or "-"):
        return _problem(request, "signin")
    form = {"client_id": pair[0], "client_secret": pair[1], "code": code, "redirect_uri": _callback(provider)}
    try:
        response = _finish(provider, form, request)
    except (KeyError, ValueError, httpx.HTTPError, SpecError):
        response = _problem(request, "signin")
    response.delete_cookie("s2p_state")
    response.delete_cookie("s2p_next")
    return response


def _finish(provider, form, request):
    back = RedirectResponse("/app/connections", 303)
    if provider == "github":
        data = github.session(httpx.post("https://github.com/login/oauth/access_token", data=form, headers={"Accept": "application/json"}, timeout=15).json())
        who = github.whoami(data["token"])
        owner = f"gh-{who['id']}" if config.CLOUD else "local"
        to = request.cookies.get("s2p_next", "")
        known = store.get("user", owner, owner) or {}
        if known.get("blocked"):
            return _problem(request, "blocked")
        if config.CLOUD and not known and not store.site()["signups"] and not admin.listed(who["login"]):
            return _problem(request, "closed")
        store.save_connection(owner, "github", who["login"], data | {"login": who["login"], "app": True})
        if config.CLOUD:
            store.put("user", owner, known | {"since": known.get("since") or store.now(), "name": who.get("name") or who["login"], "login": who["login"], "avatar": who["avatar_url"]}, owner)
            token = secrets.token_urlsafe(32)
            store.put("session", "", {"user": owner, "until": time.time() + 7 * 86400}, _hash(token))
            back = RedirectResponse(to if DASHBOARD.fullmatch(to) else "/app/", 303)
            _cookie(back, "s2p", token, 7 * 86400)
        return back
    owner = user(request)
    if provider == "google":
        data = httpx.post("https://oauth2.googleapis.com/token", data=form | {"grant_type": "authorization_code"}, timeout=15).json()
        who = httpx.get("https://openidconnect.googleapis.com/v1/userinfo", headers={"Authorization": f"Bearer {data['access_token']}"}, timeout=15).json()
        store.save_connection(owner, "email", who["email"], {"type": "google", "user": who["email"], "access_token": data["access_token"], "refresh_token": data["refresh_token"], "expires": time.time() + data["expires_in"]})
    else:
        hook = httpx.post("https://slack.com/api/oauth.v2.access", data=form, timeout=15).json()["incoming_webhook"]
        messages.connect_slack(owner, hook["url"])
        store.change("connection", owner, f"{owner}:slack", lambda c: c.update(label=hook["channel"]))
    return back


class DeleteAccount(BaseModel):
    login: str


@app.delete("/api/account")
def delete_account(body: DeleteAccount, request: Request, owner: str = Depends(user)):
    """Remove everything kept about one person. Cannot be undone."""
    who = store.get("user", owner, owner)
    if not who:
        raise SpecError("There are no accounts on this computer.")
    if body.login.strip().lower() != who["login"].lower():
        raise SpecError("Type your GitHub name exactly to confirm.")
    runs = store.find("run", owner)
    if any(r["status"] == "running" for r in runs):
        raise SpecError("An integration is still working. Wait for it to finish, then try again.")
    for r in runs:
        shutil.rmtree(pipeline.workspace(r["id"]), ignore_errors=True)
    for s in store.find("session", ""):
        if s["user"] == owner:
            store.delete("session", "", s["id"])
    store.forget(owner)
    r = JSONResponse({"ok": True})
    r.delete_cookie("s2p")
    return r


@app.post("/auth/logout")
def logout(request: Request):
    store.delete("session", "", _hash(request.cookies.get("s2p", "")))
    r = JSONResponse({"ok": True})
    r.delete_cookie("s2p")
    return r


@app.post("/auth/admin/logout")
def admin_logout(request: Request):
    store.delete("session", "", _hash(request.cookies.get("s2p_admin", "")))
    r = JSONResponse({"ok": True})
    r.delete_cookie("s2p_admin")
    return r


def _admin(request: Request):
    """The admin's email, or None. A dashboard login does not count."""
    if not config.CLOUD:
        return "This computer"
    s = store.get("session", "", _hash(request.cookies.get("s2p_admin", "")))
    return s["login"] if s and s.get("admin") and s["until"] > time.time() and s["login"] == admin.email() else None


class AdminLogin(BaseModel):
    email: str = Field(max_length=200)
    password: str = Field(max_length=200)


@app.post("/auth/admin/login")
def admin_login(body: AdminLogin, request: Request):
    source = request.headers.get("fly-client-ip") or (request.client.host if request.client else "")
    if not config.CLOUD or not admin.check_login(body.email, body.password, source):
        raise HTTPException(403, "That email or password is not right.")
    token = secrets.token_urlsafe(32)
    store.put("session", "", {"user": "", "login": admin.email(), "admin": True, "until": time.time() + admin.HOURS * 3600}, _hash(token))
    r = JSONResponse({"ok": True})
    _cookie(r, "s2p_admin", token, admin.HOURS * 3600)
    return r


app.include_router(admin.router(_admin, _summary, _remove))

@app.get("/healthz")
def health():
    store.site()  # fails when the disk or database is gone
    return {"ok": True}


def _portal(name, path, pages):
    """Every page of a portal is the same file, which reads the address. Unknown addresses get a real 404."""
    files = (WEB / name).resolve()
    full = (files / path).resolve()
    if path and full.is_relative_to(files) and full.is_file():
        return FileResponse(full)
    known = pages.fullmatch(f"/{name}/{path}")
    return FileResponse(files / "index.html" if known else WEB / "404.html", 200 if known else 404)


@app.get("/app/admin")
def old_admin():
    return RedirectResponse("/admin/", 308)


@app.get("/app/{path:path}")
def dashboard(path: str):
    return _portal("app", path, DASHBOARD)


@app.get("/admin/{path:path}")
def admin_portal(path: str):
    return _portal("admin", path, PORTAL)


if WEB.is_dir():
    app.mount("/", StaticFiles(directory=WEB, html=True))
