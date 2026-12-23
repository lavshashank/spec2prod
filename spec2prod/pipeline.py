"""Moves a run through its stages: Read, Build, Test, Prove, Ship, Pull request. Pauses for approval after Read, Prove and Ship."""
import json
import logging
import re
import shutil
import threading

from . import changes, claude, codegen, config, github, messages, offline, pdf, policies, product, prove, sandbox, specgen, store
from .model import ApiModel, Rule
from .pdf import SpecError

log = logging.getLogger("spec2prod")
MAX_ATTEMPTS = 3
_stopping = set()  # runs an admin asked to stop; each stops the next time it saves


def workspace(run_id):
    return config.DATA / "runs" / run_id


def create(owner, name, data, contact_email="", repo="", previous="", integrate=False, auto=False, request=""):
    run_id = store.new_id()
    ws = workspace(run_id)
    ws.mkdir(parents=True)
    (ws / "spec.pdf").write_bytes(data)
    run = store.put("run", owner, {
        "owner": owner, "name": name, "contact_email": contact_email, "repo": repo, "status": "running", "stage": "read", "gate": None,
        "engine": claude.engine(claude.client(owner))[0], "model": None, "answers": {}, "rules": [], "attempts": [], "patches": [],
        "integrate": integrate, "auto": auto, "request": request, "note": "", "product": None,
        "previous": previous, "previous_name": (store.get("run", owner, previous) or {}).get("name", "") if previous else "", "changes": [], "carried": {}, "code_changes": [],
        "checklist": [], "independent_mock": None, "summary": "", "error": "", "pr_url": "", "created": store.now(), "updated": store.now()}, run_id)
    start(run)
    return run


def stop(run_id):
    _stopping.add(run_id)


def start(run):
    _stopping.discard(run["id"])
    threading.Thread(target=_work, args=(run["owner"], run["id"]), daemon=True).start()


def update(run, **changes):
    if run["id"] in _stopping:
        raise SpecError("Stopped by an admin.")
    run.update(changes, updated=store.now())
    store.put("run", run["owner"], run, run["id"])


def event(run, kind, title, detail="", **extra):
    store.put("event", run["owner"], {"kind": kind, "stage": run["stage"], "title": title, "detail": detail, "at": store.now(), **extra}, parent=run["id"])


def _work(owner, run_id):
    run = store.get("run", owner, run_id)
    try:
        while run["status"] == "running":
            STAGES[run["stage"]](run)
    except (SpecError, sandbox.SandboxError) as error:
        _fail(run, str(error))
    except Exception:
        log.exception("run %s failed", run_id)
        _fail(run, "Something went wrong inside Spec2Prod. Retry this step; if it fails again, check the server log.")


def _fail(run, reason):
    _stopping.discard(run["id"])
    update(run, status="failed", error=reason)
    event(run, "fail", "Stopped", reason)
    _notify(run, "Needs attention", f"{run['name']} stopped at {run['stage'].capitalize()}. {reason}")


def _pause(run, gate, title, detail):
    if run.get("auto"):
        event(run, "info", f"{title}: went ahead without asking", detail)
        _advance(run, gate, None)
        update(run)
        return _after(run, gate)
    update(run, status="waiting", gate=gate)
    event(run, "gate", title, detail)
    _notify(run, "Approval needed", f"{run['name']}: {title}. {detail}")


def _notify(run, title, body):
    if store.settings(run["owner"])["team_updates"]:
        sent = messages.team_update(run, title, body)
        for m in sent:
            if m["status"] != "sent":
                event(run, "info", f"Team update on {m['channel']} was not sent", m["error"])


def resume_interrupted():
    """After a restart nothing is working on runs marked as running, so let the user retry them."""
    for run in store.find("run"):
        if run["status"] == "running":
            update(run, status="failed", error="Spec2Prod was closed while this was running. Retry to continue.")
    policies.resume_interrupted()
    for m in store.find("message"):
        if m["status"] == "sending":  # may or may not have gone out, so never resend on its own
            m |= {"status": "failed", "error": "Spec2Prod closed while sending. Check your sent mail before trying again."}
            run = next((r for r in store.find("run") if r["id"] == m["run"]), None)
            if run:
                store.put("message", run["owner"], m, m["id"])


# --- user actions -----------------------------------------------------------

def _advance(r, gate, answers):
    """Move past an approval. Unanswered questions take the earlier or suggested answer."""
    r.update(status="running", gate=None, stage={"read": "build", "prove": "ship", "ship": "pr"}[gate], updated=store.now())
    if gate == "read":
        allowed = {q["id"]: [o["value"] for o in q["options"]] for q in r["model"]["questions"]}
        r["answers"] = {}
        for q in r["model"]["questions"]:
            a = (answers or {}).get(q["id"])
            a = str(a).strip()[:200] if a else r.get("carried", {}).get(q["id"], q["suggested"])
            r["answers"][q["id"]] = a if q["kind"] == "note" or a in allowed[q["id"]] else q["suggested"]


def _after(run, gate):
    """The provider's emails that follow an approval, once each."""
    kind = {"prove": "signoff", "ship": "golive"}.get(gate)
    if not kind or any(x["kind"] == kind for x in store.find("message", run["owner"], run["id"])):
        return
    m = ApiModel.model_validate(run["model"])
    if gate == "prove":
        _provider_mail(run, kind, *messages.signoff_text(m, run["checklist"], run["attempts"][-1]["results"]), ["signoff/checklist.xlsx", "signoff/evidence.csv"])
    else:
        _provider_mail(run, kind, *messages.golive_text(m))


def approve(owner, run_id, gate, answers=None):
    def go(r):
        if r["status"] != "waiting" or r["gate"] != gate:
            return False
        _advance(r, gate, answers)

    run = store.change("run", owner, run_id, go)
    if not run:
        raise SpecError("This step is not waiting for approval.")
    event(run, "you", f"You approved {({'read': 'the API model', 'prove': 'the sign-off pack', 'ship': 'the go-live plan'})[gate]}")
    _after(run, gate)
    start(run)
    return run


def _provider_mail(run, kind, subject, body, attachments=()):
    msg = messages.provider_email(run, kind, subject, body, attachments, auto=not run.get("auto"))  # nobody checked it in a hands-off run
    if msg["status"] == "sent":
        event(run, "message", "Email sent to the provider", f"{subject}, to {msg['to']}")
    else:
        event(run, "message", "Email to the provider drafted", msg["error"] or "It waits in Messages until you send it.")


def ask_provider(owner, run_id):
    run = store.get("run", owner, run_id)
    m = ApiModel.model_validate(run["model"])
    msg = messages.provider_email(run, "questions", *messages.questions_text(m), auto=False)
    event(run, "message", "Questions for the provider drafted", "They wait in Messages until you send them.")
    return msg


def retry(owner, run_id, repo=None):
    def go(r):
        no_pr = r["status"] == "done" and not r["pr_url"]
        if r["status"] != "failed" and not (no_pr and repo):
            return False
        if repo:
            r["repo"] = repo
        r.update(status="running", error="", updated=store.now())

    run = store.change("run", owner, run_id, go)
    if not run:
        raise SpecError("There is nothing to retry.")
    start(run)
    return run


def revise(owner, run_id, note, log=""):
    """Change the product again: before the pull request opens, or on its branch afterwards."""
    def go(r):
        if not r.get("product") or not (r["status"] == "done" or (r["status"] == "waiting" and r["gate"] == "ship")):
            return False
        r.update(status="running", gate=None, stage="integrate", note=note, log=log, updated=store.now())

    run = store.change("run", owner, run_id, go)
    if not run:
        raise SpecError("The product can be changed once the agent has finished its first version.")
    event(run, "you", "You asked for a change", note)
    start(run)
    return run


def fix_checks(owner, run_id):
    """Hand the product's own failing checks to the agent, which changes the same pull request."""
    run = store.get("run", owner, run_id)
    if not run.get("product") or not run["pr_url"]:
        raise SpecError("Only a pull request in an imported product can be fixed this way.")
    now = github.pull(owner, run["pr_url"], logs=True)
    failed = [c for c in now["checks"] or [] if c["result"] == "failed"]
    if now["state"] != "open":
        raise SpecError(f"That pull request is already {now['state']}.")
    if not failed:
        raise SpecError("No checks are failing right now.")
    return revise(owner, run_id, f"Fix the failing checks: {', '.join(c['name'] for c in failed)}", "\n\n".join(f"--- {c['name']} ---\n{c['log'] or 'No log is available.'}" for c in failed)[-24000:])


# --- stages -----------------------------------------------------------------

def _read(run):
    data = (workspace(run["id"]) / "spec.pdf").read_bytes()
    lines = pdf.read(data)
    pages = pdf.pages(lines)
    (workspace(run["id"]) / "spec.json").write_text(json.dumps(pages))
    c = claude.client(run["owner"])
    run["engine"], name = claude.engine(c)
    event(run, "step", f"Reading {len(pages)} pages", f"{name} is reading the spec, including its tables." if c else "Using the offline engine, which has fixed rules and no AI.")
    m = claude.read_spec(c, data, pages) if c else offline.read(lines)
    if problems := m.problems():
        raise SpecError("The spec is missing something needed to continue: " + "; ".join(problems) + ".")
    # Ids come from us, so duplicates in the model's output cannot mix up answers.
    for i, q in enumerate(m.questions, 1):
        q.id = f"Q{i}"
    update(run, model=m.model_dump(), name=f"{m.provider} {m.version}".strip() or run["name"])
    _compare(run, m)
    event(run, "ok", "API model ready", f"{len(m.endpoints)} endpoints, {len(m.errors)} error codes and {len(m.checklist)} checklist items, each linked to its page.")
    for q in m.questions:
        event(run, "question", q.text, q.why, pages=q.pages)
    policies.start(run)
    n = len(m.questions)
    _pause(run, "read", "Check the API model", f"The agent has {n} question{'s' * (n != 1)} for you." if n else "Approve it to start building.")


def _previous(run):
    old = store.get("run", run["owner"], run["previous"]) if run.get("previous") else None
    return old if old and old["model"] else None


def _compare(run, m):
    """For a new version of a spec: what changed, and which earlier answers still hold."""
    if not (old := _previous(run)):
        return
    was = ApiModel.model_validate(old["model"])
    found = changes.compare(was, m)
    update(run, changes=found, carried=changes.carried_answers(was, old["answers"], m))
    if was.provider.lower() != m.provider.lower():
        event(run, "fail", "This may be a different provider", f"The earlier spec was from {was.provider}. This one says {m.provider}.")
    breaking = sum(c["breaking"] for c in found)
    event(run, "info", f"{len(found)} change{'s' * (len(found) != 1)} since {old['name']}" if found else f"No differences from {old['name']}",
          f"{breaking} can break the current client." if breaking else "None should break the current client.")


def _build(run):
    ws, m = workspace(run["id"]), ApiModel.model_validate(run["model"])
    rules = [Rule(field=q.field, rule=q.kind, arg=run["answers"].get(q.id, q.suggested), source=f"Your answer to: {q.text}") for q in m.questions if q.kind != "note"]
    fields = {f.name for e in m.endpoints for f in e.fields}
    answered = {r.field for r in rules}
    known = [k for k in store.find("memory", run["owner"]) if k["provider"] == m.provider and k["rule"]["field"] in fields - answered]
    for k in known:
        rules.append(Rule(**k["rule"]))
        event(run, "memory", f"Remembered: {k['rule']['field']} uses {k['rule']['rule'].replace('_', ' ')}", k["rule"]["source"])
    if old := _previous(run):
        have = {r.field for r in rules}
        for r in changes.carried_rules(ApiModel.model_validate(old["model"]), old["rules"], m):
            if r["field"] not in have:
                rules.append(Rule(**r))
                event(run, "memory", f"Carried over from {old['name']}: {r['field']} uses {r['rule'].replace('_', ' ')}", r["source"])
        by_hand = sorted({p["file"] for p in old["patches"] if p["file"] != "client/rules.py"})
        if by_hand:
            event(run, "info", "Earlier code fixes were not carried over", f"{', '.join(by_hand)} was written again from the new spec. The UAT cases will show if a fix is still needed.")
    shutil.rmtree(ws / "client", ignore_errors=True)
    shutil.rmtree(ws / "uat", ignore_errors=True)
    codegen.write_client(ws, m, rules)
    cases = codegen.uat_cases(m, rules)
    codegen.write_cases(ws, cases)
    update(run, rules=[r.model_dump() for r in rules], stage="test", attempts=[], patches=[])
    event(run, "ok", "Client written", "Separate UAT and production settings, typed requests, retries and masked logs.")
    event(run, "ok", f"{len(cases)} UAT cases written", f"{sum(c['kind'] == 'positive' for c in cases)} positive and {sum(c['kind'] == 'negative' for c in cases)} negative.")


def _attempt(run, ws, m):
    results, text = sandbox.run_uat(ws, m)
    failed = [r["id"] for r in results if not r["passed"]]
    run["attempts"].append({"at": store.now(), "passed": len(results) - len(failed), "failed": len(failed), "results": results})
    update(run)
    if failed:
        event(run, "fail", f"{len(failed)} of {len(results)} cases failed", ", ".join(failed))
    else:
        event(run, "ok", f"All {len(results)} cases passed", "Against the mock provider, inside the sandbox.")
    return failed, text


def _test(run):
    ws, m = workspace(run["id"]), ApiModel.model_validate(run["model"])
    rules = [Rule(**r) for r in run["rules"]]
    update(run, independent_mock=sandbox.truth_for(m)[1])
    event(run, "step", "Running UAT cases", "In a sandbox that can reach only the mock provider.")
    failed, text = _attempt(run, ws, m)
    learned = []

    def on_rule(rule, page):
        learned.append((rule, page))
        update(run, rules=[r.model_dump() for r in rules])

    def on_patch(path, before, after, why):
        run["patches"].append({"file": path, "why": why, "diff": claude.diff(path, before, after), "at": store.now()})
        update(run)
        event(run, "fix", f"Patched {path}", why, file=path)

    summary = ""
    if failed:
        c = claude.client(run["owner"])
        if c and run["engine"] != "offline":
            event(run, "step", "Reading the failures", f"{claude.engine(c)[1]} is comparing the logs with the spec.")
            left = MAX_ATTEMPTS

            def run_tests():
                nonlocal failed, left
                if not left:
                    raise ValueError("No test runs left. Finish with what a person needs to find out.")
                left -= 1
                failed, out = _attempt(run, ws, m)
                return out

            summary = claude.fix_tests(c, ws, m, json.loads((ws / "spec.json").read_text()), rules, text, run_tests, on_rule, on_patch)
            if summary:
                event(run, "info", "What the agent found", summary)
            failed, _ = _attempt(run, ws, m)  # never trust a last edit that was not tested
        else:
            for _ in range(MAX_ATTEMPTS):
                results = run["attempts"][-1]["results"]
                fixes = offline.diagnose(m, {r["got"]["code"] for r in results if not r["passed"] and r["got"]["code"]}, rules)
                if not fixes:
                    break
                before = (ws / "client/rules.py").read_text()
                changed = {f.field for f in fixes}
                rules = [r for r in rules if r.field not in changed] + fixes
                codegen.write_rules(ws, rules)
                for f in fixes:
                    on_rule(f, None)
                on_patch("client/rules.py", before, (ws / "client/rules.py").read_text(), "; ".join(f.source for f in fixes))
                failed, _ = _attempt(run, ws, m)
                if not failed:
                    break
    if failed:
        raise SpecError(f"{len(failed)} UAT cases still fail after {len(run['attempts'])} runs. " + (summary or "Ask the agent in chat what the failing codes mean, or ask the provider."))
    if run["independent_mock"]:  # a lesson only counts when the mock enforces more than our own reading
        for rule, _ in learned:
            store.put("memory", run["owner"], {"provider": m.provider, "rule": rule.model_dump(), "run": run["id"], "at": store.now()}, f"{run['owner']}:{m.provider}:{rule.field}")
            event(run, "memory", f"Saved for next time: {rule.field} uses {rule.rule.replace('_', ' ')}", rule.source)
    last = run["attempts"][-1]
    _notify(run, "UAT finished", f"{run['name']}: all {last['passed']} cases pass against the mock provider, after {len(run['attempts'])} run{'s' * (len(run['attempts']) != 1)}.")
    update(run, stage="integrate" if run.get("integrate") else "prove")


def _branch(run, m):
    slug = re.sub(r"[^a-z0-9]+", "-", m.provider.lower()).strip("-") or "provider"
    return slug, f"spec2prod/{slug}-{run['id']}"


def _integrate(run):
    """Change the user's own product, in a copy of their repo."""
    ws, m, note = workspace(run["id"]), ApiModel.model_validate(run["model"]), run["note"]
    c = claude.client(run["owner"])
    if not c:
        raise SpecError("Changing your product needs an AI provider. Connect one in Connections, then retry this step.")
    info = product.load(ws) if note else None
    if not info:
        event(run, "step", f"Importing {run['repo']}")
        info = product.fetch(run["owner"], run["repo"], ws, _branch(run, m)[1] if note and run["pr_url"] else "")
        secret = [p for p, why in info["closed"].items() if "secret" in why]
        event(run, "ok", f"Imported {info['files']} files", f"Left out because they may hold secrets: {', '.join(secret[:5])}{' and more' if len(secret) > 5 else ''}." if secret else "")
    old = _previous(run)
    was = (run["product"] if note else None) or {"client_dir": ((old or {}).get("product") or {}).get("client_dir", ""), "changes": []}
    turn, first = max([x["round"] for x in was["changes"]], default=0) + 1, {}
    update(run, product={"repo": run["repo"], "sha": info["sha"], "client_dir": was["client_dir"], "summary": "", "changes": was["changes"]})
    event(run, "step", "Changing the product", f"{claude.engine(c)[1]} is reading the code and adding the integration.")

    def on_change(path, before, after, why):
        start = first.setdefault(path, before)
        kept = [x for x in run["product"]["changes"] if (x["file"], x["round"]) != (path, turn)]
        mine = next((x for x in run["product"]["changes"] if (x["file"], x["round"]) == (path, turn)), None)
        whys = mine["why"] if mine else []
        if after != start:
            text = claude.diff(path, start, after)
            body = text.splitlines()[2:]
            kept.append({"file": path, "round": turn, "new": not start, "why": whys if why in whys else [*whys, why], "diff": text,
                         "added": sum(x.startswith("+") for x in body), "removed": sum(x.startswith("-") for x in body)})
        run["product"]["changes"] = kept
        update(run)
        event(run, "fix", f"{'Changed' if before else 'Added'} {path}", why, product=path)

    summary, folder = product.integrate(c, ws, m, info, run["rules"], run["request"], note, run.get("log", ""), was["client_dir"], on_change)
    files = {x["file"] for x in run["product"]["changes"] if x["round"] == turn}
    if not files and not note:
        raise SpecError(f"The agent made no changes to the product. {summary}")
    run["product"] |= {"summary": summary, "client_dir": folder}
    update(run, note="", log="", stage="ship" if run["checklist"] else "prove")
    event(run, "ok", f"{len(files)} product file{'s' * (len(files) != 1)} changed" if files else "No files needed to change", summary)


def _prove(run):
    ws, m = workspace(run["id"]), ApiModel.model_validate(run["model"])
    cases, results = json.loads((ws / "uat/cases.json").read_text()), run["attempts"][-1]["results"]
    rows = prove.assess(ws, m, cases, results)
    prove.write(ws, m, cases, results, rows)
    policies.write(run)
    old = _previous(run)
    update(run, checklist=rows, code_changes=changes.code(workspace(old["id"]) / "client", ws / "client") if old else [])
    done, yours = sum(r["status"] == "pass" for r in rows), sum(r["status"] == "needs_you" for r in rows)
    event(run, "ok", "Sign-off pack ready", "checklist.xlsx, evidence.csv and runbook.md")
    _pause(run, "prove", "Check the sign-off pack", f"{done} of {len(rows)} items have evidence. {yours} need details from your team.")


def _ship(run):
    if run.get("product"):
        n = len({x["file"] for x in run["product"]["changes"]})
        return _pause(run, "ship", "Check the product changes", f"{n} files changed. Approving {'updates the pull request' if run['pr_url'] else 'opens a pull request'} in {run['repo']}. Your product's own tests have not been run.")
    _pause(run, "ship", "Check the go-live runbook", f"Approving opens a pull request in {run['repo']}." if run["repo"] else "No GitHub repo is chosen, so approving finishes the run without a pull request.")


PR_FILES = ("client/*.py", "uat/run_uat.py", "uat/cases.json", "signoff/*")


def _pr(run):
    ws, m = workspace(run["id"]), ApiModel.model_validate(run["model"])
    if run["repo"]:
        event(run, "step", f"{'Updating the' if run['pr_url'] else 'Opening a'} pull request in {run['repo']}")
        slug, branch = _branch(run, m)
        mine = run.get("product")
        # Where the tested client now lives in the product, a second copy would only drift.
        files = {str(p.relative_to(ws)): p.read_bytes() for g in (("uat/cases.json", "signoff/*") if mine and mine["client_dir"] else PR_FILES) for p in ws.glob(g) if p.is_file()}
        last = run["attempts"][-1]
        left = "\n".join(f"- [ ] {r['id']}: {r['requirement']}" for r in run["checklist"] if r["status"] != "pass")
        body = (f"Client, UAT cases and sign-off pack for {m.title} {m.version}, generated by Spec2Prod.\n\n"
                f"- {last['passed']} of {last['passed'] + last['failed']} UAT cases pass. {prove.MOCK_NOTE}\n- Test fixes made by the agent: {len(run['patches'])}\n\n"
                f"Still needed from your team:\n\n{left or '- Nothing'}\n")
        extra = {}
        if mine:
            info = product.load(ws)
            if not info:
                raise SpecError("The copy of your product is gone. Start this integration again.")
            extra = {"changes": product.contents(ws, info, {x["file"] for x in mine["changes"]}), "start": info["sha"], "message": f"Integrate {m.provider}\n\n{mine['summary']}"}
            body = (f"{mine['summary']}\n\n**Your product's own tests have not been run by Spec2Prod.** Let your checks run on this pull request before merging."
                    + ("" if mine["client_dir"] else " The client was rewritten in this product's language, so the UAT results below are for the Python version it was written from.") + f"\n\n## The integration\n\n{body}")
        if run.get("auto") and m.questions:
            body += "\n## Please confirm\n\nThe spec is unclear on these points, and nobody was asked:\n\n" + "\n".join(f"- [ ] {q.text} Used: {run['answers'].get(q.id, q.suggested)}" for q in m.questions) + "\n"
        update_of = run["previous_name"] if run.get("previous") else ""
        if update_of:
            body += f"\n## Changes since {update_of}\n\n{changes.text(run['changes']) or 'None found in the spec.'}\n"
        url = github.open_pull_request(run["owner"], run["repo"], branch, f"integrations/{slug}", files, f"Update {m.provider} to {m.version}" if update_of else f"Add {m.provider} integration", body, **extra)
        event(run, "ok", "Pull request updated" if run["pr_url"] else "Pull request opened", url, url=url)
        update(run, pr_url=url)
        product.forget(ws)
    update(run, status="done")
    event(run, "ok", "Finished", "Next: run the same cases in the provider's own UAT environment.")
    _notify(run, "Integration ready", f"{run['name']} is ready for review." + (f" {run['pr_url']}" if run["pr_url"] else ""))


STAGES = {"read": _read, "build": _build, "test": _test, "integrate": _integrate, "prove": _prove, "ship": _ship, "pr": _pr}


# --- chat -------------------------------------------------------------------

def chat(run, text):
    owner, ws = run["owner"], workspace(run["id"])
    store.put("chat", owner, {"from": "you", "text": text, "at": store.now()}, parent=run["id"])
    pages = json.loads((ws / "spec.json").read_text()) if (ws / "spec.json").exists() else []

    def draft_email(subject, body):
        messages.provider_email(run, "custom", subject, body, auto=False)
        event(run, "message", "Email to the provider drafted", subject)

    def post_update(title, body):
        sent = messages.team_update(run, title, body)
        if not sent:
            return "Not sent: no Slack or team email is connected."
        return " ".join(f"{m['channel'].capitalize()}: {'sent' if m['status'] == 'sent' else 'failed, ' + m['error']}." for m in sent)

    def change_product(request):
        revise(owner, run["id"], request)
        return "Started. The pull request is updated when it finishes." if run.get("auto") else "Started. The engineer approves the result before it reaches GitHub."

    c = claude.client(owner)
    if c:
        keep = ("name", "status", "stage", "gate", "contact_email", "repo", "error", "pr_url", "model", "answers", "rules", "patches", "checklist")
        state = {k: run[k] for k in keep} | {"attempts": [{k: a[k] for k in ("passed", "failed")} for a in run["attempts"]], "last_results": run["attempts"][-1]["results"] if run["attempts"] else []}
        if mine := run.get("product"):
            state["product"] = {k: mine[k] for k in ("repo", "client_dir", "summary")} | {"changed_files": [{k: x[k] for k in ("file", "why")} for x in mine["changes"]]}
        if found := policies.view(run):
            state["policies"] = {"country": found["country"], "rules": [{k: i[k] for k in ("title", "status", "mention", "pages", "points", "source")} for i in found["items"]]}
        reply = claude.chat(c, ws, pages, state, store.find("chat", owner, run["id"])[-20:], draft_email, post_update, change_product if run.get("product") else None)
    else:
        reply = offline_chat(run, pages, text, draft_email, post_update)
    return store.put("chat", owner, {"from": "agent", "text": reply, "at": store.now(), "engine": claude.engine(c)[0]}, parent=run["id"])


def offline_chat(run, pages, text, draft_email, post_update):
    low = text.lower()
    m = ApiModel.model_validate(run["model"]) if run["model"] else None
    where = {"running": "working on", "waiting": "waiting for your approval at", "failed": "stopped at", "done": "finished with"}[run["status"]]
    status = f"This run is {where} {run['stage'].capitalize()}." + (f" The last test run passed {run['attempts'][-1]['passed']} and failed {run['attempts'][-1]['failed']}." if run["attempts"] else "")
    if m:
        for e in m.errors:
            if re.search(rf"\b{re.escape(e.code.lower())}\b", low):
                fixed = next((r for r in run["rules"] if r["field"] == e.field and r["source"].startswith(e.code)), None)
                return f"{e.code} means \"{e.message}\": {e.meaning} (spec page {e.page})." + (f" I fixed it by changing how {e.field} is sent." if fixed else "")
        if "provider" in low and ("mail" in low or "ask" in low):
            draft_email(*(messages.questions_text(m) if m.questions else messages.golive_text(m)))
            return "I drafted an email to the provider. It waits in Messages until you send it."
        for e in m.endpoints:
            for f in e.fields:
                if re.search(rf"\b{re.escape(f.name.lower())}\b", low):
                    rule = next((r for r in run["rules"] if r["field"] == f.name), None)
                    return f"{f.name} is {'mandatory' if f.required else 'optional'} in {e.name}: {f.description} (spec page {f.page})." + (f" I send it with the rule {rule['rule'].replace('_', ' ')}. {rule['source']}" if rule else "")
    if "slack" in low or "team" in low:
        return post_update(run["name"], status)
    if "fix" in low or "patch" in low or "fail" in low:
        return "I made these fixes: " + " ".join(p["why"] + "." for p in run["patches"]) if run["patches"] else f"No fixes so far. {status}"
    return f"{status} Without an AI provider I can only answer about error codes, field names, fixes and status, or draft a provider email and post a team update."
