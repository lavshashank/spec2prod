"""The admin portal, separate from the dashboard. In the cloud it has its own email and password, set with `spec2prod admin-login`.

On a personal computer its owner is the admin and there is no login. Admins see names, counts and status. They cannot open
other people's specs, code, messages, chats or keys.
"""
import hashlib
import os
import re
import secrets
import shutil
import sys
import threading
import time
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from . import claude, config, pipeline, providers, sandbox, store
from .pdf import SpecError

STARTED = time.time()
HOURS = 8  # how long an admin login lasts


def listed(login):
    """Dashboard users who cannot be blocked. This does not open the admin portal, which has its own email and password."""
    return bool(login) and login.lower() in {a.strip().lower() for a in os.environ.get("SPEC2PROD_ADMINS", "").split(",")}


def is_admin(owner):
    return not config.CLOUD or listed((store.get("user", owner, owner) or {}).get("login", ""))


def _scrypt(password, salt):
    return hashlib.scrypt(password.encode(), salt=salt, n=2**15, r=8, p=1, maxmem=2**26, dklen=32)


def set_login(email, password):
    """Set the one email and password that open the admin portal, and log out whoever is in it."""
    email = email.strip().lower()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise SpecError("That is not an email address.")
    if not 12 <= len(password) <= 200:
        raise SpecError("Use 12 to 200 characters.")
    salt = secrets.token_bytes(16)
    store.put("admin", "", {"email": email, "salt": salt.hex(), "hash": _scrypt(password, salt).hex()}, "admin")
    for s in store.find("session", ""):
        if s.get("admin"):
            store.delete("session", "", s["id"])


def email():
    """Who may log in to the admin portal, or empty when no password has been set."""
    return (store.get("admin", "", "admin") or {}).get("email", "")


_tries = {}
_guard = threading.Lock()


def check_login(address, password, source):
    """True when both are right. Each source gets 5 wrong tries, and everyone together 100, in 15 minutes."""
    with _guard:
        now = time.time()
        for k in list(_tries):
            _tries[k] = [t for t in _tries[k] if t > now - 900]
            if not _tries[k]:
                del _tries[k]
        if len(_tries.get(source, [])) >= 5 or sum(map(len, _tries.values())) >= 100:
            raise HTTPException(429, "Too many tries. Wait 15 minutes.")
        _tries.setdefault(source, []).append(now)  # counted first, so parallel guesses cannot slip through
        saved = store.get("admin", "", "admin") or {"email": "", "salt": "00" * 16, "hash": ""}
        same = secrets.compare_digest(_scrypt(password, bytes.fromhex(saved["salt"])).hex(), saved["hash"] or "-")
        ok = bool(saved["email"]) and secrets.compare_digest(address.strip().lower().encode(), saved["email"].encode()) and same
        if ok:
            _tries.pop(source, None)
        return ok


def _name(owner):
    u = store.get("user", owner, owner) or {}
    return u.get("login") or u.get("name") or "This computer"


def _log(who, action):
    store.put("audit", "", {"who": who, "action": action, "at": store.now()})


def _folder_size(path):
    return sum(f.stat().st_size for f in path.rglob("*") if f.is_file()) if path.is_dir() else 0


def router(signed_in, summary, remove_run):
    """`signed_in` gives the admin's name or None; the other two come from the main API so both show and delete runs the same way."""
    def admin(request: Request):
        who = signed_in(request)
        if not who:
            raise HTTPException(401, "Log in to the admin portal.")
        return who

    r = APIRouter(prefix="/api/admin")

    @r.get("/session")
    def session(request: Request):
        who = signed_in(request)
        return {"cloud": config.CLOUD, "signed_in": bool(who), "login": who or "", "ready": bool(email())}

    @r.get("")
    def overview(_: str = Depends(admin)):
        runs, usage, messages = store.owned("run"), store.owned("usage"), store.owned("message")
        users = dict(store.owned("user")) if config.CLOUD else {"local": {"name": "This computer"}}
        people = []
        for owner, u in users.items():
            mine = [d for o, d in runs if o == owner]
            people.append({"id": owner, "name": _name(owner), "since": u.get("since", ""), "blocked": bool(u.get("blocked")), "admin": is_admin(owner), "runs": len(mine),
                           "done": sum(d["status"] == "done" for d in mine), "last": max((d["updated"] for d in mine), default=""),
                           "tokens": sum(d["input"] + d["output"] for o, d in usage if o == owner), "sent": sum(d["status"] == "sent" for o, d in messages if o == owner)})
        today = datetime.now(timezone.utc).date()
        days = [(today - timedelta(days=n)).isoformat() for n in range(13, -1, -1)]
        ai = {}
        for _o, d in usage:
            t = ai.setdefault((d.get("provider", "claude"), d.get("model", claude.MODEL)), {"calls": 0, "tokens": 0})
            t["calls"] += 1
            t["tokens"] += d["input"] + d["output"]
        return {
            "people": sorted(people, key=lambda p: p["last"], reverse=True),
            "runs": [summary(d) | {"owner": o, "owner_name": _name(o)} for o, d in sorted(runs, key=lambda x: x[1]["updated"], reverse=True)],
            "days": [{"day": day, "finished": sum(d["created"][:10] == day and d["status"] == "done" for _o, d in runs), "other": sum(d["created"][:10] == day and d["status"] != "done" for _o, d in runs)} for day in days],
            "ai": [{"provider": providers.PROVIDERS[p][0], "model": m} | v for (p, m), v in ai.items()],
            "sent": sum(d["status"] == "sent" for _o, d in messages), "not_sent": sum(d["status"] == "failed" for _o, d in messages),
            "site": store.site(), "log": list(reversed(store.find("audit", "")))[:50],
            "system": {"cloud": config.CLOUD, "sandbox": sandbox.kind(), "python": sys.version.split()[0], "up_seconds": int(time.time() - STARTED),
                       "data_bytes": _folder_size(config.DATA), "free_bytes": shutil.disk_usage(config.DATA).free,
                       "sign_in": {p: bool(config.oauth(p)) for p in ("github", "google", "slack")}, "shared_key": bool(os.environ.get("ANTHROPIC_API_KEY"))},
        }

    class Site(BaseModel):
        paused: bool
        signups: bool
        runs_per_day: int = Field(ge=1, le=1000)
        notice: str = Field(max_length=200)

    @r.put("/site")
    def save_site(body: Site, who: str = Depends(admin)):
        old, new = store.site(), body.model_dump() | {"notice": body.notice.strip()}
        said = {"paused": lambda v: "Paused new integrations" if v else "Allowed new integrations", "signups": lambda v: "Opened sign-ups" if v else "Closed sign-ups",
                "runs_per_day": lambda v: f"Set the daily limit to {v} integrations", "notice": lambda v: f"Set the notice to: {v}" if v else "Removed the notice"}
        store.put("site", "", new, "site")
        for k, v in new.items():
            if v != old[k]:
                _log(who, said[k](v))
        return store.site()

    class Block(BaseModel):
        blocked: bool

    @r.post("/people/{person}/block")
    def block(person: str, body: Block, who: str = Depends(admin)):
        if is_admin(person):
            raise SpecError("Admins cannot be blocked.")
        if not store.change("user", person, person, lambda u: u.update(blocked=body.blocked)):
            raise HTTPException(404, "No such person.")
        if body.blocked:
            for d in store.find("run", person):
                if d["status"] == "running":
                    pipeline.stop(d["id"])
        _log(who, f"{'Blocked' if body.blocked else 'Unblocked'} {_name(person)}")
        return {"ok": True}

    def the_run(run_id):
        found = next(((o, d) for o, d in store.owned("run") if d["id"] == run_id), None)
        if not found:
            raise HTTPException(404, "No such integration.")
        return found

    @r.post("/runs/{run_id}/stop")
    def stop(run_id: str, who: str = Depends(admin)):
        owner, run = the_run(run_id)
        if run["status"] != "running":
            raise SpecError("This integration is not working on anything.")
        pipeline.stop(run_id)
        _log(who, f"Stopped {run['name']} for {_name(owner)}")
        return {"ok": True}

    @r.post("/runs/{run_id}/retry")
    def retry(run_id: str, who: str = Depends(admin)):
        owner, run = the_run(run_id)
        pipeline.retry(owner, run_id)
        _log(who, f"Retried {run['name']} for {_name(owner)}")
        return {"ok": True}

    @r.delete("/runs/{run_id}")
    def delete(run_id: str, who: str = Depends(admin)):
        owner, run = the_run(run_id)
        remove_run(run)
        _log(who, f"Deleted {run['name']} for {_name(owner)}")
        return {"ok": True}

    return r
