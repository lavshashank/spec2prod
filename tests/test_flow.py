"""End-to-end tests with the offline engine and a scripted Claude. Nothing leaves the machine."""
import json
import tempfile
import threading
import time
from pathlib import Path
from types import SimpleNamespace as NS

import pytest
from fastapi.testclient import TestClient

from spec2prod import changes, claude, config, messages, offline, pdf, pipeline, product, sandbox, providers, specgen, store

needs_sandbox = pytest.mark.skipif(not sandbox.kind(), reason="no supported sandbox here")


@pytest.fixture
def api(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA", tmp_path)
    monkeypatch.setattr(store, "_db", None)
    monkeypatch.setattr(store, "_fernet", None)
    for k in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"):
        monkeypatch.delenv(k, raising=False)
    from spec2prod.app import app
    with TestClient(app, base_url="http://localhost") as c:
        yield c


def wait(api, run_id, *want):
    for _ in range(300):
        r = api.get(f"/api/runs/{run_id}").json()
        if r["status"] != "running":
            assert r["status"] in want, r["error"]
            return r
        time.sleep(0.1)
    raise AssertionError("timed out")


def start(api, sample="sample-bureau", **form):
    return api.post("/api/runs", data={"sample": sample, **form}).json()["id"]


def approve(api, i, gate, **answers):
    r = api.post(f"/api/runs/{i}/approve", json={"gate": gate, "answers": answers})
    assert r.status_code == 200, r.text


@needs_sandbox
def test_bureau_fixes_itself_and_remembers(api):
    i = start(api, contact_email="desk@samplebureau.example")
    r = wait(api, i, "waiting")
    assert [q["field"] for q in r["model"]["questions"]] == ["testFlag", "dateOfBirth"]
    approve(api, i, "read")
    r = wait(api, i, "waiting")
    assert r["gate"] == "prove"
    assert [a["failed"] > 0 for a in r["attempts"]] == [True, False]
    status = {c["id"]: c["status"] for c in r["checklist"]}
    assert status == {"C1": "pass", "C2": "pass", "C3": "pass", "C4": "pass", "C5": "pass", "C6": "needs_you", "C7": "needs_you", "C8": "drafted", "C9": "needs_you"}
    approve(api, i, "prove")
    assert wait(api, i, "waiting")["gate"] == "ship"
    approve(api, i, "ship")
    r = wait(api, i, "done")
    assert [(m["kind"], m["status"]) for m in r["messages"]] == [("signoff", "draft"), ("golive", "draft")]
    # Second run starts from the saved rule and passes first time.
    j = start(api)
    wait(api, j, "waiting")
    approve(api, j, "read")
    assert [a["failed"] for a in wait(api, j, "waiting")["attempts"]] == [0]


@needs_sandbox
def test_billpay_needs_no_new_code(api):
    i = start(api, "sample-billpay")
    wait(api, i, "waiting")
    approve(api, i, "read")
    r = wait(api, i, "waiting")
    assert r["attempts"][-1]["failed"] == 0 and r["rules"][0]["rule"] == "to_paise"


@needs_sandbox
def test_wrong_answers_are_corrected(api):
    i = start(api)
    wait(api, i, "waiting")
    approve(api, i, "read", Q1="UAT=Y;PROD=N", Q2="%d%m%Y")
    r = wait(api, i, "waiting")
    assert r["attempts"][-1]["failed"] == 0


@needs_sandbox
def test_sandbox_blocks_network_and_home(tmp_path):
    m = offline.read(pdf.read(specgen.sample_billpay()))
    ws, escape = tmp_path / "run", tmp_path / "escape"
    (ws / "uat").mkdir(parents=True)
    with tempfile.NamedTemporaryFile("w", dir=Path.home(), prefix=".spec2prod-test-") as private:
        private.write("private")
        private.flush()
        (ws / "uat/run_uat.py").write_text(
            "import json,urllib.request\nout={}\n"
            "def t(n,f):\n try: f(); out[n]='allowed'\n except Exception as e: out[n]='blocked'\n"
            "t('net',lambda:urllib.request.urlopen('http://1.1.1.1',timeout=3))\n"
            f"t('home',lambda:open({private.name!r}).read())\n"
            f"t('write',lambda:open({str(escape)!r},'w'))\n"
            "t('own',lambda:open('uat/mine','w'))\n"
            "json.dump(out,open('uat/results.json','w'))\n")
        out, _ = sandbox.run_uat(ws, m)
    assert out["net"] == "blocked" and out["home"] == "blocked" and out["own"] == "allowed"
    assert not escape.exists()  # Linux gives the run a private /tmp, so only the real folder shows whether a write got out


def test_other_sites_cannot_use_the_local_server(api):
    assert api.post("/api/runs", data={"sample": "sample-bureau"}, headers={"origin": "https://evil.example"}).status_code == 403
    assert api.get("/api/state", headers={"host": "evil.example"}).status_code == 400


def test_files_stay_inside_the_run(api):
    i = start(api)
    wait(api, i, "waiting")
    assert api.get(f"/api/runs/{i}/file", params={"path": "../../spec2prod.db"}).status_code == 404
    assert api.get(f"/api/runs/{i}/file", params={"path": "spec.pdf"}).status_code == 200


def test_bad_uploads_are_explained(api):
    r = api.post("/api/runs", files={"file": ("x.pdf", b"hello")})
    assert r.status_code == 400 and "PDF" in r.json()["detail"]


def test_scanned_pdf_upload_explains_how_to_continue(api):
    # A valid PDF containing only a blank page has no text layer, like a scan.
    from reportlab.pdfgen.canvas import Canvas
    import io

    content = io.BytesIO()
    canvas = Canvas(content)
    canvas.showPage()
    canvas.save()
    r = api.post("/api/runs", files={"file": ("scan.pdf", content.getvalue(), "application/pdf")})
    assert r.status_code == 200
    run = wait(api, r.json()["id"], "failed")
    assert run["error"] == (
        "This PDF has no readable text. It may be a scan, which Spec2Prod cannot read yet. "
        "Upload a text-based PDF, or run OCR on the scan and save it as a searchable PDF first."
    )


def test_a_message_is_sent_once_and_only_in_auto_mode(api, monkeypatch):
    sent = []

    class Smtp:
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def quit(self): pass
        def send_message(self, e): sent.append(e)

    monkeypatch.setattr(messages, "_smtp", lambda s: Smtp())
    assert api.post("/api/connections/email", json={"preset": "gmail", "user": "me@example.com", "secret": "abcd efgh"}).status_code == 200
    raw = (config.DATA / "spec2prod.db").read_bytes() + (config.DATA / "spec2prod.db-wal").read_bytes()
    assert b"abcdefgh" not in raw
    run = {"id": "r1", "owner": "local", "name": "Test", "contact_email": "desk@example.com"}
    m = messages.provider_email(run, "custom", "Hi", "Body")
    assert m["status"] == "draft" and not sent
    assert api.post(f"/api/messages/{m['id']}/send").json()["status"] == "sent"
    assert api.post(f"/api/messages/{m['id']}/send").status_code == 400 and len(sent) == 1
    api.put("/api/settings", json={"provider_email": "auto", "team_updates": True, "team_email": ""})
    assert messages.provider_email(run, "custom", "Hi", "Body")["status"] == "sent"
    assert sent[-1]["To"] == "desk@example.com"


class ScriptedClaude:
    """Stands in for the API: returns the queued replies and records the requests."""
    def __init__(self, *replies, policies=False):
        self.replies, self.requests, self.policies, self.searches = list(replies), [], policies, 0
        self.beta = NS(messages=self)

    def stream(self, **kw):
        claude._owner.set("local")
        if not self.policies and any(t["name"] == "judge_policy" for t in kw.get("tools", [])):
            self.searches += 1  # the policy search runs beside the main agent, so it must not take its replies
            reply = NS(stop_reason="end_turn", content=[NS(type="text", text="Nothing to add.")])
        else:
            self.requests.append(json.loads(json.dumps(kw["messages"], default=vars)))
            reply = self.replies.pop(0)

        class S:
            def __enter__(self): return self
            def __exit__(self, *a): pass
            def get_final_message(self): return reply
        return S()


def tool(name, id="t1", **inp):
    return NS(stop_reason="tool_use", content=[NS(type="tool_use", id=id, name=name, input=inp)])


@needs_sandbox
def test_claude_path_reads_fixes_and_explains(api, monkeypatch):
    m = offline.read(pdf.read(specgen.sample_bureau()))
    fake = ScriptedClaude(
        NS(stop_reason="end_turn", parsed_output=m, content=[]),
        tool("read_spec_page", page=8),
        tool("write_file", path="uat/cases.json", content="[]", reason="cheat"),
        tool("set_field_rule", field="operatorId", rule="digits_only", arg="", spec_page=8, reason="E117 allows digits only"),
        tool("run_tests"),
        NS(stop_reason="end_turn", content=[NS(type="text", text="operatorId takes digits only (page 8).")],
           usage=NS(input_tokens=100, cache_read_input_tokens=50, cache_creation_input_tokens=None, output_tokens=7)),
    )
    monkeypatch.setattr(claude, "client", lambda owner: fake)
    i = start(api)
    wait(api, i, "waiting")
    approve(api, i, "read")
    r = wait(api, i, "waiting")
    assert r["engine"] == "claude" and r["attempts"][-1]["failed"] == 0
    results = [b for req in fake.requests[-1] if isinstance(req["content"], list) for b in req["content"] if b.get("type") == "tool_result"]
    assert "E117" in results[0]["content"] and results[1]["is_error"]
    assert api.get("/api/usage").json()["ai"] == [{"provider": "Claude", "model": claude.MODEL, "task": "fix", "calls": 1, "input": 150, "output": 7}]
    assert any(e["title"] == "What the agent found" for e in r["events"])
    assert fake.searches == 1  # the policy search started by itself
    assert "Credit Information Companies" in (pipeline.workspace(i) / "signoff/policies.md").read_text()


@needs_sandbox
def test_another_provider_runs_the_whole_flow(api, monkeypatch):
    m = offline.read(pdf.read(specgen.sample_bureau()))
    sent = []

    def call(name, **args):
        return {"role": "assistant", "content": None, "tool_calls": [{"id": "c1", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}, "extra_content": {"google": {"thought_signature": "sig"}}}]}

    def say(text):
        return {"role": "assistant", "content": text}

    replies = [say("Sure"), call("ready", word="ok"), say('{"provider": 1}'), say(f"```json\n{m.model_dump_json()}\n```"),
               call("set_field_rule", field="operatorId", rule="digits_only", arg="", spec_page=8, reason="E117 allows digits only"), call("run_tests"), say("Fixed operatorId.")]

    def request(method, url, headers, json, timeout):
        def reply(status, data):
            return NS(status_code=status, json=lambda: data)
        if headers["Authorization"] != "Bearer good-key":
            return reply(400, [{"error": {"message": "API key not valid: bad-key"}}])
        if url.endswith("/models"):
            return reply(200, {"data": [{"id": "models/gemini-a"}, {"id": "models/gemini-embedding"}]})
        if any(t["function"]["name"] == "judge_policy" for t in json.get("tools", [])):
            return reply(200, {"choices": [{"finish_reason": "stop", "message": say("Nothing to add.")}]})
        sent.append(json)
        return reply(200, {"choices": [{"finish_reason": "stop", "message": replies.pop(0)}], "usage": {"prompt_tokens": 10, "completion_tokens": 2}})

    monkeypatch.setattr(providers.httpx, "request", request)
    bad = api.post("/api/connections/gemini", json={"secret": "bad-key"})
    assert bad.status_code == 400 and bad.json()["detail"] == "Gemini did not accept that key."
    assert api.post("/api/connections/gemini", json={"secret": "good-key"}).status_code == 200
    assert api.get("/api/ai/gemini/models").json() == ["gemini-a"]
    assert api.get("/api/state").json()["engine"] == "offline"  # not in use until a model is chosen
    assert "did not call a tool" in api.put("/api/ai", json={"provider": "gemini", "model": "gemini-a"}).json()["detail"]
    assert api.put("/api/ai", json={"provider": "gemini", "model": "gemini-a"}).status_code == 200
    assert api.get("/api/state").json()["engine_name"] == "Gemini"
    i = start(api)
    wait(api, i, "waiting")
    assert "provider" in sent[3]["messages"][-1]["content"]  # the bad first answer was sent back with its problems
    approve(api, i, "read")
    r = wait(api, i, "waiting")
    assert r["engine"] == "gemini" and r["attempts"][-1]["failed"] == 0 and not replies
    assert sent[-1]["messages"][2]["tool_calls"][0]["extra_content"]["google"]["thought_signature"] == "sig"
    assert {u["task"]: u["calls"] for u in api.get("/api/usage").json()["ai"]} == {"check": 2, "read": 2, "fix": 3, "policies": 1}
    api.delete("/api/connections/gemini")
    assert api.get("/api/state").json()["engine"] == "offline"


def test_own_model_link_must_be_safe(api, monkeypatch):
    for link in ("http://10.0.0.5/v1", "file:///etc/passwd", ""):
        assert api.post("/api/connections/custom", json={"secret": "", "host": link}).status_code == 400
    monkeypatch.setattr(providers.httpx, "request", lambda *a, **k: NS(status_code=200, json=lambda: {"data": [{"id": "local"}]}))
    assert api.post("/api/connections/custom", json={"secret": "", "host": "http://localhost:11434/v1/"}).status_code == 200
    monkeypatch.setattr(config, "CLOUD", True)
    assert "custom" not in providers.available() and providers.client("local", "custom", "local") is None


@needs_sandbox
def test_team_hears_on_slack(api, monkeypatch):
    posts = []
    monkeypatch.setattr(messages.httpx, "post", lambda url, json, **kw: posts.append((url, json["text"])) or NS(status_code=200))
    assert api.post("/api/connections/slack", json={"secret": "https://example.com/x"}).status_code == 400
    assert api.post("/api/connections/slack", json={"secret": "https://hooks.slack.com/services/T/B/x"}).status_code == 200
    i = start(api)
    wait(api, i, "waiting")
    approve(api, i, "read")
    r = wait(api, i, "waiting")
    assert [t.split("*")[1] for _, t in posts] == ["Approval needed", "UAT finished", "Approval needed"]
    assert all(m["status"] == "sent" for m in r["messages"])
    assert api.get("/api/usage").json()["messages"] == 3


@needs_sandbox
def test_admin_stops_retries_and_deletes(api, monkeypatch):
    go, real = threading.Event(), pipeline.pdf.read
    monkeypatch.setattr(pipeline.pdf, "read", lambda data: go.wait(10) and real(data))
    i = start(api)
    assert api.delete(f"/api/admin/runs/{i}").status_code == 400  # still working
    assert api.post(f"/api/admin/runs/{i}/stop").status_code == 200
    go.set()
    assert wait(api, i, "failed")["error"] == "Stopped by an admin."
    assert api.post(f"/api/admin/runs/{i}/retry").status_code == 200
    wait(api, i, "waiting")
    assert api.delete(f"/api/admin/runs/{i}").status_code == 200
    seen = api.get("/api/admin").json()
    assert seen["runs"] == [] and len(seen["log"]) == 3 and seen["system"]["sandbox"]


@needs_sandbox
def test_new_version_keeps_what_still_applies(api, monkeypatch):
    i = start(api, contact_email="desk@samplebureau.example")
    wait(api, i, "waiting")
    assert api.post(f"/api/runs/{i}/versions").status_code == 400  # not tested yet
    approve(api, i, "read", Q1="UAT=Y;PROD=N")  # the wrong answer, which the tests correct
    old = wait(api, i, "waiting")
    j = api.post(f"/api/runs/{i}/versions").json()["id"]
    r = wait(api, j, "waiting")
    found = {(c["area"], c["name"]): c for c in r["changes"]}
    assert set(found) == {("Sign-in", "Access code lifetime"), ("Field", "mobileNo"), ("Field", "enquiryPurpose"), ("Format", "dateOfBirth"),
                          ("Error code", "E102"), ("Error code", "E118"), ("Checklist", "C10")}
    assert [c["breaking"] for c in r["changes"]] == [True] * 4 + [False] * 3
    assert list(r["carried"]) == ["Q1"]  # the date question has new evidence, so its old answer is dropped
    assert r["contact_email"] == old["contact_email"] and r["previous_name"] == "Sample Bureau 2.4"
    approve(api, j, "read")
    r = wait(api, j, "waiting")
    assert r["attempts"][-1]["failed"] == 0 and next(x for x in r["rules"] if x["field"] == "operatorId")["rule"] == "digits_only"
    assert {c["file"] for c in r["code_changes"]} >= {"client/models.py", "client/rules.py"}
    opened = []
    monkeypatch.setattr(pipeline.github, "open_pull_request", lambda *a: opened.append(a) or "https://github.com/acme/pay/pull/2")
    store.change("run", "local", j, lambda x: x.update(repo="acme/pay"))
    approve(api, j, "prove")
    wait(api, j, "waiting")
    approve(api, j, "ship")
    wait(api, j, "done")
    assert opened[0][5] == "Update Sample Bureau to 2.5" and "- **Breaking** Field `enquiryPurpose`" in opened[0][6]
    assert api.delete(f"/api/runs/{i}").status_code == 200 and api.get(f"/api/runs/{j}").status_code == 200


def test_changes_are_sorted_by_what_breaks():
    old = offline.read(pdf.read(specgen.sample_bureau()))
    new = old.model_copy(deep=True)
    assert changes.compare(old, new) == []
    new.endpoints[0].path = "/v2/reports/individual"
    new.endpoints[1].fields.pop()
    new.endpoints[0].fields[0].max_length = 40
    new.errors.pop()
    assert [(c["kind"], c["area"], c["breaking"]) for c in changes.compare(old, new)] == [
        ("changed", "Endpoint", True), ("removed", "Field", True), ("changed", "Field", False), ("removed", "Error code", False)]
    assert "**Breaking** Endpoint" in changes.text(changes.compare(old, new))


@needs_sandbox
def test_agent_changes_an_imported_product_through_to_the_pull_request(api, monkeypatch):
    def fetch(owner, repo, ws, ref=""):
        fetched.append(ref)
        for path, text in {"app/loans.py": "def apply(form):\n    return save(form)\n", "app/__init__.py": "", "README.md": "# Pay\n"}.items():
            (ws / product.COPY / path).parent.mkdir(parents=True, exist_ok=True)
            (ws / product.COPY / path).write_text(text)
        info = {"repo": repo, "ref": ref, "sha": "c0", "files": 3, "modes": {}, "closed": {".env": "may hold secrets"}}
        (ws / product.INFO).write_text(json.dumps(info))
        return info

    def say(text):
        return NS(stop_reason="end_turn", content=[NS(type="text", text=text)])

    fetched, opened = [], []
    monkeypatch.setattr(product, "fetch", fetch)
    monkeypatch.setattr(pipeline.github, "check_push", lambda *a: None)
    monkeypatch.setattr(pipeline.github, "open_pull_request", lambda *a, **kw: opened.append((a, kw)) or "https://github.com/acme/pay/pull/3")
    form = {"repo": "acme/pay", "integrate": "true", "auto": "true", "request": "Check credit before a loan is saved"}
    assert "needs an AI provider" in api.post("/api/runs", data={"sample": "sample-bureau", **form}).json()["detail"]
    fake = ScriptedClaude(
        NS(stop_reason="end_turn", parsed_output=offline.read(pdf.read(specgen.sample_bureau())), content=[]),
        tool("set_field_rule", field="operatorId", rule="digits_only", arg="", spec_page=8, reason="E117 allows digits only"), tool("run_tests"), say("Fixed operatorId."),
        tool("read_product_file", path=".env", start_line=1),
        tool("write_product_file", path=".github/workflows/x.yml", content="on: push", reason="no"),
        tool("write_product_file", path="../../out.py", content="x = 1", reason="no"),
        tool("edit_product_file", path="app/loans.py", old_text="    return save(form)", new_text="    return save(", reason="broken"),
        tool("add_client", folder_path="app/sample_bureau"),
        tool("edit_product_file", path="app/loans.py", old_text="    return save(form)", new_text="    check_credit(form)\n    return save(form)", reason="Checks credit first."),
        say("Loans now check credit first."))
    monkeypatch.setattr(claude, "client", lambda owner: fake)
    i = start(api, contact_email="desk@samplebureau.example", **form)
    r = wait(api, i, "done")
    turns = [b for m in fake.requests[-1] if isinstance(m["content"], list) for b in m["content"] if b.get("type") == "tool_result"]
    assert [b["is_error"] for b in turns] == [True] * 4 + [False] * 2
    assert "Check credit before" in fake.requests[-1][0]["content"]
    (args, kw), = opened
    assert args[1] == "acme/pay" and "client/api.py" not in args[4] and "uat/cases.json" in args[4]
    assert kw["start"] == "c0" and b"check_credit" in kw["changes"]["app/loans.py"][0] and "app/sample_bureau/api.py" in kw["changes"]
    assert "own tests have not been run" in args[6] and "Please confirm" in args[6]
    assert next(x for x in r["product"]["changes"] if x["file"] == "app/loans.py")["added"] == 1 and r["product"]["client_dir"] == "app/sample_bureau"
    assert all(m["status"] == "draft" for m in r["messages"]) and not (pipeline.workspace(i) / product.COPY).exists()
    assert not any(f.startswith(".product") for f in api.get(f"/api/runs/{i}/files").json())
    # Ask for another change: the agent continues on the pull request's branch.
    fake.replies = [tool("edit_product_file", path="README.md", old_text="# Pay", new_text="# Pay\n\nSet the UAT keys.", reason="Documents the keys."), say("Documented the keys.")]
    assert api.post(f"/api/runs/{i}/revise", json={"note": "Document the settings"}).status_code == 200
    r = wait(api, i, "done")
    assert fetched == ["", f"spec2prod/sample-bureau-{i}"] and len(opened) == 2 and "README.md" in opened[1][1]["changes"]
    assert len(r["messages"]) == 2 and r["product"]["summary"] == "Documented the keys."
    # Failing checks on the pull request go back to the agent with their logs.
    checks = [{"name": "tests", "url": "", "result": "failed", "log": "AssertionError: score"}]
    monkeypatch.setattr(pipeline.github, "pull", lambda *a, **kw: {"state": "open", "conflict": False, "checks": checks})
    fake.replies = [tool("edit_product_file", path="app/loans.py", old_text="    return save(form)", new_text="    form.checked = True\n    return save(form)", reason="Fixes the test."), say("Fixed the test.")]
    assert api.post(f"/api/runs/{i}/fix-checks").status_code == 200
    assert wait(api, i, "done")["product"]["summary"] == "Fixed the test." and len(opened) == 3
    assert "AssertionError: score" in fake.requests[-1][0]["content"]
    checks.clear()
    assert "No checks" in api.post(f"/api/runs/{i}/fix-checks").json()["detail"]
    # Without hands-off mode, the changes wait for approval before they reach GitHub.
    store.change("run", "local", i, lambda x: x.update(auto=False))
    fake.replies = [say("Nothing to change.")]
    api.post(f"/api/runs/{i}/revise", json={"note": "Anything else?"})
    assert wait(api, i, "waiting")["gate"] == "ship" and len(opened) == 3


def test_policies_come_with_every_integration(api, monkeypatch):
    i = start(api)
    r = wait(api, i, "waiting")
    p = r["policies"]
    assert (p["country"], p["kinds"], p["status"]) == ("India", ["Credit bureau"], "ready")
    said = {x["id"]: x for x in p["items"]}
    assert said["cicra"]["mention"] == "covered" and said["cicra"]["pages"] and said["cert-in"]["mention"] == "missing"
    assert "bbps" not in said
    assert api.get("/api/policies").json()[0]["missing"] == sum(x["mention"] == "missing" for x in p["items"])
    assert api.post(f"/api/runs/{i}/policies", json={"country": "<b>"}).status_code == 400
    assert api.post(f"/api/runs/{i}/policies", json={"country": "Kenya"}).json()["items"] == []
    assert api.post(f"/api/runs/{i}/policies", json={"country": "India"}).json()["items"] == p["items"]

    page = "https://regulator.example/rules"
    rule = dict(title="Example Rule", authority="Regulator", reference="1", status="In force", who="Lenders", requirements="- Keep logs\n- Ask first", mention_in_spec="missing", spec_pages="", reason="Not mentioned")
    judge = tool("judge_policy")
    judge.content[0].input = dict(id="cicra", mention_in_spec="named", spec_pages="4, 99", reason="Consent field")
    results = NS(stop_reason="pause_turn", content=[NS(type="web_search_tool_result", content=[NS(url=page)])])
    c = ScriptedClaude(results, tool("add_policy", link="https://made-up.example/", **rule), tool("add_policy", link=page, **rule),
                       judge, NS(stop_reason="end_turn", content=[NS(type="text", text="Done.")]), policies=True)
    monkeypatch.setattr(claude, "client", lambda owner: c)
    api.post(f"/api/runs/{i}/policies", json={"country": "India"})
    for _ in range(100):
        p = api.get(f"/api/runs/{i}").json()["policies"]
        if p["status"] == "ready":
            break
        time.sleep(0.05)
    said = {x["title"]: x for x in p["items"]}
    assert not p["error"] and said["Example Rule"]["url"] == page and said["Example Rule"]["points"] == ["Keep logs", "Ask first"]
    assert "search results" in json.dumps(c.requests[2])  # a link it never found is refused
    judged = next(x for x in p["items"] if x["id"] == "cicra")
    assert (judged["mention"], judged["pages"]) == ("named", [4])

    monkeypatch.setattr(claude, "client", lambda owner: None)
    api.delete(f"/api/runs/{i}")
    assert not store.find("policy")
