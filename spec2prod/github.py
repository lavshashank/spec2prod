"""Copies a repo for the agent to work on, pushes its files to a new branch and opens a pull request. It never merges."""
import re
import tempfile
import time
from contextlib import contextmanager

import httpx

from . import config, store
from .pdf import SpecError

API = "https://api.github.com"
REPO = re.compile(r"[\w.-]+/[\w.-]+")
MAX_ARCHIVE = 150_000_000


def _http(token):
    return httpx.Client(base_url=API, timeout=30, headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "spec2prod"})


def token(owner):
    secret = store.connection(owner, "github")
    if not secret:
        raise SpecError("Connect GitHub first.")
    if secret.get("expires") and secret["expires"] < time.time() + 60:
        pair = config.oauth("github")
        r = httpx.post("https://github.com/login/oauth/access_token", headers={"Accept": "application/json"}, timeout=15, data={
            "client_id": pair[0], "client_secret": pair[1], "grant_type": "refresh_token", "refresh_token": secret["refresh_token"]}) if pair else None
        data = r.json() if r is not None and r.status_code == 200 else {}
        if "access_token" not in data:
            raise SpecError("Your GitHub sign-in has expired. Sign in again.")
        secret |= session(data)
        store.save_connection(owner, "github", secret["login"], secret)
    return secret["token"]


def session(data):
    """The parts of GitHub's token response that are kept."""
    return {"token": data["access_token"], "refresh_token": data.get("refresh_token"), "expires": time.time() + data["expires_in"] if data.get("expires_in") else None}


def whoami(tok):
    with _http(tok) as h:
        r = h.get("/user")
    if r.status_code != 200:
        raise SpecError("GitHub did not accept that token.")
    return r.json()


def connect_token(owner, tok):
    login = whoami(tok)["login"]
    store.save_connection(owner, "github", login, {"token": tok, "login": login, "app": False})


def repos(owner):
    """Repos the user can push to. With the GitHub App, only the ones they picked."""
    secret, out = store.connection(owner, "github"), []
    with _http(token(owner)) as h:
        if secret.get("app"):
            urls = [f"/user/installations/{i['id']}/repositories" for i in _ok(h.get("/user/installations", params={"per_page": 100}))["installations"]]
        else:
            urls = ["/user/repos"]
        for url in urls:
            for page in range(1, 6):
                data = _ok(h.get(url, params={"per_page": 100, "page": page, **({} if secret.get("app") else {"sort": "pushed"})}))
                items = data["repositories"] if isinstance(data, dict) else data
                out += [r["full_name"] for r in items if r.get("permissions", {}).get("push")]
                if len(items) < 100:
                    break
    return out


def _ok(r):
    if r.status_code >= 400:
        reason = {401: "Your GitHub sign-in is no longer valid.", 403: "GitHub refused. Check that Spec2Prod may write code and open pull requests in this repo.",
                  404: "GitHub could not find that repo, or Spec2Prod has no access to it."}
        raise SpecError(reason.get(r.status_code, f"GitHub returned an error ({r.status_code})."))
    return r.json()


def check_push(owner, repo):
    """Fail early, before any work is done, when the repo cannot be reached or written to."""
    if not REPO.fullmatch(repo):
        raise SpecError("Choose a repo from the list.")
    with _http(token(owner)) as h:
        if not _ok(h.get(f"/repos/{repo}")).get("permissions", {}).get("push"):
            raise SpecError("You do not have write access to that repo, so a pull request cannot be opened there.")


@contextmanager
def archive(owner, repo, ref=""):
    """Yields (commit, file) for a compressed copy of the repo at a branch, or at its default branch."""
    with _http(token(owner)) as h, tempfile.TemporaryFile() as out:
        branch = ref or _ok(h.get(f"/repos/{repo}"))["default_branch"]
        r = h.get(f"/repos/{repo}/git/ref/heads/{branch}")
        if r.status_code in (404, 409):
            raise SpecError("The branch of that pull request is gone, so it cannot be changed. Start a new integration." if ref else "That repo is empty. Add a first commit, such as a README, and try again.")
        sha, size = _ok(r)["object"]["sha"], 0
        with h.stream("GET", f"/repos/{repo}/tarball/{sha}", follow_redirects=True) as r:
            if r.status_code >= 400:
                r.read()
                _ok(r)
            for part in r.iter_bytes():
                size += len(part)
                if size > MAX_ARCHIVE:
                    raise SpecError("This repo is too large to import. The limit is 150 MB compressed.")
                out.write(part)
        out.seek(0)
        yield sha, out


def open_pull_request(owner, repo, branch, folder, files, title, body, changes=None, start="", message=""):
    """`files` maps paths inside `folder` to bytes, and `changes` maps paths in the repo to (bytes, mode).
    A new branch starts at commit `start`, the one the agent read. Safe to repeat: the same branch and pull request are updated."""
    import base64
    with _http(token(owner)) as h:
        base = _ok(h.get(f"/repos/{repo}"))["default_branch"]
        ref = h.get(f"/repos/{repo}/git/ref/heads/{base}")
        if ref.status_code in (404, 409):
            raise SpecError("That repo is empty. Add a first commit, such as a README, and try again.")
        existing = h.get(f"/repos/{repo}/git/ref/heads/{branch}")
        parent = existing.json()["object"]["sha"] if existing.status_code == 200 else start or ref.json()["object"]["sha"]
        put = {f"{folder}/{p}": (data, "100644") for p, data in files.items()} | (changes or {})
        tree_base = _ok(h.get(f"/repos/{repo}/git/commits/{parent}"))["tree"]["sha"]
        tree = [{"path": p, "mode": mode, "type": "blob",
                 "sha": _ok(h.post(f"/repos/{repo}/git/blobs", json={"content": base64.b64encode(data).decode(), "encoding": "base64"}))["sha"]} for p, (data, mode) in sorted(put.items())]
        sha = _ok(h.post(f"/repos/{repo}/git/trees", json={"base_tree": tree_base, "tree": tree}))["sha"]
        if sha != tree_base:
            commit = _ok(h.post(f"/repos/{repo}/git/commits", json={"message": message or title, "tree": sha, "parents": [parent]}))["sha"]
            if existing.status_code == 200:
                _ok(h.patch(f"/repos/{repo}/git/refs/heads/{branch}", json={"sha": commit}))
            else:
                _ok(h.post(f"/repos/{repo}/git/refs", json={"ref": f"refs/heads/{branch}", "sha": commit}))
        opened = _ok(h.get(f"/repos/{repo}/pulls", params={"head": f"{repo.split('/')[0]}:{branch}", "state": "open"}))
        if opened:
            return opened[0]["html_url"]
        return _ok(h.post(f"/repos/{repo}/pulls", json={"title": title, "head": branch, "base": base, "body": body}))["html_url"]


def pull(owner, url, logs=False):
    """The pull request as it is now, with its checks. `checks` is None when the GitHub App may not read them."""
    found = re.fullmatch(r"https://github\.com/([\w.-]+/[\w.-]+)/pull/(\d+)", url)
    if not found:
        raise SpecError("This pull request cannot be looked up.")
    repo, number = found.groups()
    with _http(token(owner)) as h:
        p = _ok(h.get(f"/repos/{repo}/pulls/{number}"))
        out = {"state": "merged" if p.get("merged") else p["state"], "conflict": p.get("mergeable") is False, "checks": None}
        r = h.get(f"/repos/{repo}/commits/{p['head']['sha']}/check-runs", params={"per_page": 100})
        if r.status_code in (403, 404):
            return out
        out["checks"] = [{"name": c["name"], "url": c.get("html_url") or "", "result": "running" if c["status"] != "completed" else "passed" if c["conclusion"] in ("success", "neutral", "skipped") else "failed"}
                         for c in _ok(r)["check_runs"]]
        if logs:
            for c, shown in zip(_ok(r)["check_runs"], out["checks"]):
                if shown["result"] == "failed":
                    said = c.get("output") or {}
                    text = "\n".join(filter(None, [said.get("title"), said.get("summary"), said.get("text")]))
                    job = h.get(f"/repos/{repo}/actions/jobs/{c['id']}/logs", follow_redirects=True)  # for GitHub Actions, a check is a job
                    if job.status_code == 200:
                        text += "\n" + job.text
                    shown["log"] = text.strip()[-8000:]
        return out
