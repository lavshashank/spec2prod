"""GitHub pull requests and cloud sign-in, against a fake GitHub."""
import io
import json
import tarfile
import time

import httpx
import pytest
from fastapi.testclient import TestClient

from spec2prod import config, github, product, store
from spec2prod.pdf import SpecError


class FakeGitHub:
    def __init__(self):
        self.refs, self.trees, self.pulls, self.calls = {"main": "c0"}, {}, [], []
        self.user, self.push, self.tarball, self.parents = 1, True, b"", []
        self.checks = None

    def __call__(self, req):
        path, method = req.url.path, req.method
        body = json.loads(req.content) if req.content and "json" in req.headers.get("content-type", "") else {}
        self.calls.append((method, path))
        r = "/repos/acme/pay"
        if path == "/login/oauth/access_token":
            return httpx.Response(200, json={"access_token": f"t{self.user}"})
        if path == "/user":
            return httpx.Response(200, json={"id": self.user, "login": f"dev{self.user}", "name": None, "avatar_url": ""})
        if path == r:
            return httpx.Response(200, json={"default_branch": "main", "permissions": {"push": self.push}})
        if path == f"{r}/tarball/c0":
            return httpx.Response(302, headers={"location": "https://codeload.example/acme/pay"})
        if path == "/acme/pay":
            assert "authorization" not in req.headers  # the token stays with GitHub's API
            return httpx.Response(200, content=self.tarball)
        if path.startswith(f"{r}/git/ref/heads/"):
            sha = self.refs.get(path.split("/heads/")[1])
            return httpx.Response(200, json={"object": {"sha": sha}}) if sha else httpx.Response(404, json={})
        if path.startswith(f"{r}/git/commits/"):
            return httpx.Response(200, json={"tree": {"sha": "t-base"}})
        if path == f"{r}/git/blobs":
            return httpx.Response(201, json={"sha": "b"})
        if path == f"{r}/git/trees":
            self.trees = {t["path"] for t in body["tree"]}
            return httpx.Response(201, json={"sha": "t-new"})
        if path == f"{r}/git/commits":
            self.parents += body["parents"]
            return httpx.Response(201, json={"sha": f"c{len(self.calls)}"})
        if path == f"{r}/git/refs":
            self.refs[body["ref"].removeprefix("refs/heads/")] = body["sha"]
            return httpx.Response(201, json={})
        if path.startswith(f"{r}/git/refs/heads/"):
            self.refs[path.split("/refs/heads/")[1]] = body["sha"]
            return httpx.Response(200, json={})
        if path == f"{r}/pulls/1":
            return httpx.Response(200, json={"state": "open", "merged": False, "mergeable": True, "head": {"sha": "h1"}})
        if path == f"{r}/commits/h1/check-runs":
            return httpx.Response(403, json={}) if self.checks is None else httpx.Response(200, json={"check_runs": self.checks})
        if path == f"{r}/actions/jobs/5/logs":
            return httpx.Response(200, text="AssertionError: score")
        if path == f"{r}/pulls":
            if method == "POST":
                self.pulls.append(body)
                return httpx.Response(201, json={"html_url": "https://github.com/acme/pay/pull/1"})
            return httpx.Response(200, json=[{"html_url": "https://github.com/acme/pay/pull/1"}] if self.pulls else [])
        return httpx.Response(404, json={})


@pytest.fixture
def gh(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA", tmp_path)
    monkeypatch.setattr(store, "_db", None)
    monkeypatch.setattr(store, "_fernet", None)
    fake = FakeGitHub()
    transport = httpx.MockTransport(fake)
    real = httpx.Client
    monkeypatch.setattr(github.httpx, "Client", lambda **kw: real(**kw, transport=transport))
    monkeypatch.setattr(httpx, "post", lambda url, **kw: real(transport=transport).post(url, **kw))
    return fake


def test_pull_request_is_opened_once_and_never_touches_main(gh):
    github.connect_token("u", "tok")
    args = ("u", "acme/pay", "spec2prod/x", "integrations/x", {"client/api.py": b"1"}, "Add X", "body")
    assert github.open_pull_request(*args) == github.open_pull_request(*args)
    assert len(gh.pulls) == 1 and gh.refs["main"] == "c0" and gh.trees == {"integrations/x/client/api.py"}
    assert not any("merge" in p for _, p in gh.calls)


def test_import_leaves_out_secrets_and_links(gh, tmp_path):
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz") as tar:
        for name, data in {"app/main.py": b"x = 1\n", ".env": b"KEY=real", ".env.example": b"KEY=\n", "logo.png": b"\x89\x00", "node_modules/a/index.js": b"1", "../evil.py": b"1", "run.sh": b"echo\n"}.items():
            item = tarfile.TarInfo(f"acme-pay-c0/{name}")
            item.size, item.mode = len(data), 0o755 if name == "run.sh" else 0o644
            tar.addfile(item, io.BytesIO(data))
        link = tarfile.TarInfo("acme-pay-c0/passwd")
        link.type, link.linkname = tarfile.SYMTYPE, "/etc/passwd"
        tar.addfile(link)
    gh.tarball = out.getvalue()
    github.connect_token("u", "tok")
    info = product.fetch("u", "acme/pay", tmp_path / "run")
    copy = tmp_path / "run" / product.COPY
    assert {str(p.relative_to(copy)) for p in copy.rglob("*") if p.is_file()} == {"app/main.py", ".env.example", "run.sh"}
    assert info["sha"] == "c0" and info["modes"] == {"run.sh": "100755"} and set(info["closed"]) == {".env", "logo.png", "passwd"}
    gh.refs["main"] = "c9"  # someone else pushed while the agent worked
    changes = product.contents(tmp_path / "run", info, ["app/main.py", "run.sh"])
    github.open_pull_request("u", "acme/pay", "spec2prod/x", "integrations/x", {"a.md": b"1"}, "Add X", "body", changes, info["sha"])
    assert gh.trees == {"integrations/x/a.md", "app/main.py", "run.sh"} and gh.parents == ["c0"] and gh.refs["main"] == "c9"
    gh.push = False
    with pytest.raises(SpecError, match="write access"):
        github.check_push("u", "acme/pay")


def test_missing_repo_is_explained(gh):
    github.connect_token("u", "tok")
    with pytest.raises(SpecError, match="could not find"):
        github.open_pull_request("u", "acme/none", "b", "f", {}, "t", "b")


def test_cloud_users_are_separate(gh, monkeypatch):
    monkeypatch.setattr(config, "CLOUD", True)
    monkeypatch.setenv("GITHUB_CLIENT_ID", "id")
    monkeypatch.setenv("GITHUB_CLIENT_SECRET", "secret")
    from spec2prod.app import app

    def sign_in(n):
        gh.user = n
        c = TestClient(app, base_url="http://localhost", follow_redirects=False)
        assert c.get("/api/runs").status_code == 401
        state = httpx.URL(c.get("/auth/github/start").headers["location"]).params["state"]
        assert c.get("/auth/github/callback", params={"code": "x", "state": "wrong"}).headers["location"].endswith("error=signin")
        state = httpx.URL(c.get("/auth/github/start").headers["location"]).params["state"]
        assert c.get("/auth/github/callback", params={"code": "x", "state": state}).headers["location"] == "/app/"
        return c

    a, b = sign_in(1), sign_in(2)
    assert a.get("/api/state").json()["user"]["login"] == "dev1"
    i = a.post("/api/runs", data={"sample": "sample-bureau"}).json()["id"]
    assert a.get(f"/api/runs/{i}").status_code == 200
    assert b.get(f"/api/runs/{i}").status_code == 404 and b.get("/api/runs").json() == []
    # Only the named admin can manage others, and sees no private content.
    from spec2prod import admin
    monkeypatch.setattr(admin, "_tries", {})
    right = {"email": "Boss@example.com", "password": "correct horse battery"}
    assert b.get("/api/admin/session").json() == {"cloud": True, "signed_in": False, "login": "", "ready": False}
    assert b.post("/auth/admin/login", json={"email": "", "password": ""}).status_code == 403  # nothing is set yet
    for bad in (("boss", "correct horse battery"), ("boss@example.com", "short")):
        with pytest.raises(SpecError):
            admin.set_login(*bad)
    admin.set_login("boss@example.com", right["password"])
    assert "horse" not in str(store.find("admin"))
    monkeypatch.setenv("SPEC2PROD_ADMINS", "Dev2")
    assert b.get("/api/admin").status_code == 401  # a dashboard login does not open the admin portal
    assert "/admin" not in b.get("/auth/github/start", params={"next": "/admin/"}).headers["set-cookie"]
    only = TestClient(app, base_url="http://localhost", follow_redirects=False)
    assert only.post("/auth/admin/login", json=right | {"password": "wrong"}).status_code == 403
    assert only.post("/auth/admin/login", json=right | {"email": "x@example.com"}).status_code == 403
    assert only.post("/auth/admin/login", json=right).status_code == 200 and only.get("/api/admin").status_code == 200
    assert only.get("/api/runs").status_code == 401  # and an admin login does not open the dashboard
    only.cookies.set("s2p", only.cookies["s2p_admin"])
    assert only.get("/api/runs").status_code == 401
    only.post("/auth/admin/logout")
    assert only.get("/api/admin").status_code == 401
    only.post("/auth/admin/login", json=right)
    admin.set_login("boss@example.com", right["password"])  # a new password logs everyone out
    assert only.get("/api/admin").status_code == 401
    assert [only.post("/auth/admin/login", json=right | {"password": "wrong"}).status_code for _ in range(6)] == [403] * 5 + [429]
    assert only.post("/auth/admin/login", json=right).status_code == 429
    admin._tries.clear()
    assert b.post("/auth/admin/login", json=right).status_code == 200 and b.get("/api/admin/session").json()["login"] == "boss@example.com"
    seen = b.get("/api/admin").json()
    assert {p["name"]: p["runs"] for p in seen["people"]} == {"dev1": 1, "dev2": 0} and "model" not in seen["runs"][0]
    assert a.get("/api/admin").status_code == 401 and a.put("/api/admin/site", json={}).status_code == 401 and a.delete(f"/api/admin/runs/{i}").status_code == 401
    site = {"paused": True, "signups": False, "runs_per_day": 1, "notice": "Back at 6"}
    assert b.put("/api/admin/site", json=site).status_code == 200 and a.get("/api/state").json()["notice"] == "Back at 6"
    assert "paused" in a.post("/api/runs", data={"sample": "sample-bureau"}).json()["detail"]
    b.put("/api/admin/site", json=site | {"paused": False})
    assert "limit of 1" in a.post("/api/runs", data={"sample": "sample-bureau"}).json()["detail"]
    with pytest.raises(AssertionError):
        sign_in(3)  # sign-ups are closed
    assert b.post("/api/admin/people/gh-2/block", json={"blocked": True}).status_code == 400
    assert b.post("/api/admin/people/gh-1/block", json={"blocked": True}).status_code == 200
    assert a.get("/api/runs").status_code == 401
    with pytest.raises(AssertionError):
        sign_in(1)
    b.post("/api/admin/people/gh-1/block", json={"blocked": False})
    assert a.get("/api/runs").status_code == 200
    assert "Blocked dev1" in [x["action"] for x in b.get("/api/admin").json()["log"]]
    a.post("/auth/logout")
    assert a.get("/api/runs").status_code == 401
    # Login returns to the page that was asked for, but only within the dashboard.
    for want, got in {f"/app/integrations/{i}": f"/app/integrations/{i}", "https://evil.example": "/app/", "//evil.example/app/": "/app/", "/app/../api/state": "/app/"}.items():
        r = a.get("/auth/github/start", params={"next": want, "switch": "1"})
        url = httpx.URL(r.headers["location"])
        assert url.params["prompt"] == "select_account"
        gh.user = 1
        assert a.get("/auth/github/callback", params={"code": "x", "state": url.params["state"]}).headers["location"] == got
    # Deleting an account removes that person's data and logins, and nobody else's.
    j = b.post("/api/runs", data={"sample": "sample-bureau"})
    mine = [r["id"] for r in a.get("/api/runs").json()]
    for _ in range(100):
        if all(r["status"] != "running" for r in a.get("/api/runs").json()):
            break
        time.sleep(0.1)
    assert "exactly" in a.request("DELETE", "/api/account", json={"login": "dev2"}).json()["detail"]
    assert a.request("DELETE", "/api/account", json={"login": "Dev1"}).status_code == 200
    assert a.get("/api/runs").status_code == 401 and not (config.DATA / "runs" / mine[0]).exists()
    assert not any(store.find(k, "gh-1") for k in ("run", "event", "connection", "user", "chat", "message", "usage"))
    assert j.status_code == 200 and len(b.get("/api/runs").json()) == 1


def test_pull_request_checks(gh, monkeypatch):
    github.connect_token("u", "tok")
    url = "https://github.com/acme/pay/pull/1"
    assert github.pull("u", url) == {"state": "open", "conflict": False, "checks": None}  # the app may not read checks
    gh.checks = [{"id": 5, "name": "tests", "status": "completed", "conclusion": "failure", "output": {"title": "1 failed"}}, {"id": 6, "name": "lint", "status": "completed", "conclusion": "success"}, {"id": 7, "name": "build", "status": "queued", "conclusion": None}]
    assert [c["result"] for c in github.pull("u", url)["checks"]] == ["failed", "passed", "running"]
    assert github.pull("u", url, logs=True)["checks"][0]["log"] == "1 failed\nAssertionError: score"
    with pytest.raises(SpecError):
        github.pull("u", "https://github.com/acme/pay/pull/1/../../../user")


def test_every_page_opens_directly_and_unknown_ones_are_404(tmp_path, monkeypatch):
    from spec2prod import app as server
    (tmp_path / "app").mkdir()
    (tmp_path / "app/index.html").write_text("dashboard")
    (tmp_path / "admin").mkdir()
    (tmp_path / "admin/index.html").write_text("portal")
    (tmp_path / "404.html").write_text("missing")
    (tmp_path.parent / "secret.txt").write_text("secret")
    monkeypatch.setattr(server, "WEB", tmp_path)
    c = TestClient(server.app, base_url="http://localhost")
    for path in ("", "messages", "connections/", "usage", "guide", "account", "memory", "integrations", "integrations/ab7b34c88a73"):
        r = c.get(f"/app/{path}")
        assert (r.status_code, r.text) == (200, "dashboard"), path
    for path in ("", "people", "integrations/", "controls", "system"):
        r = c.get(f"/admin/{path}")
        assert (r.status_code, r.text) == (200, "portal"), path
    assert c.get("/app/").headers["cache-control"] == "no-cache"
    assert c.get("/admin/nothing").status_code == 404 and c.get("/app/admin").text == "portal"
    for path in ("nothing", "integrations/../../x", "%2e%2e/%2e%2e/secret.txt", "integrations/ab/cd"):
        r = c.get(f"/app/{path}")
        assert r.status_code == 404 and "secret" not in r.text, path
