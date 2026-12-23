"""Sign-off checklist, evidence and go-live runbook."""
import csv
import json

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

from . import codegen

MOCK_NOTE = "These results come from a mock provider built for this run, not from the provider's own UAT environment. Run the same cases there before final sign-off."


def assess(ws, m, cases, results):
    """One row per checklist item. Anything a test run or generated file cannot prove is left for a person."""
    passed = {r["id"] for r in results if r["passed"]}
    evidence = [json.loads(x) for x in (ws / "uat/evidence.jsonl").read_text().splitlines()]
    by_kind = {k: [c["id"] for c in cases if c["kind"] == k] for k in ("positive", "negative")}
    renew = [c["id"] for c in cases if c["action"] == "expired"]
    leaks = _leaks(cases, evidence)
    urls = {e.name: e.base_url for e in m.environments}

    def tests(ids, what):
        good = [i for i in ids if i in passed]
        ok = bool(ids) and len(good) == len(ids)
        return ("pass" if ok else "fail"), f"{len(good)} of {len(ids)} {what} passed: {', '.join(ids)}" if ids else f"No {what} were run"

    rows = []
    for item in m.checklist:
        if item.evidence == "positive_tests":
            status, note = tests(by_kind["positive"], "positive cases")
        elif item.evidence == "negative_tests":
            status, note = tests(by_kind["negative"], "negative cases")
        elif item.evidence == "access_code_refresh":
            status, note = tests(renew, "access code renewal cases")
        elif item.evidence == "masked_logs":
            status = "fail" if leaks or not evidence else "pass"
            note = f"Unmasked values found for: {', '.join(leaks)}" if leaks else f"{len(evidence)} logged calls checked, no personal data or credentials in clear text"
        elif item.evidence == "separate_environments":
            ok = urls.get("UAT") != urls.get("PROD")
            status, note = ("pass", "client/config.py holds separate hosts and credential names for UAT and PROD") if ok else ("fail", "UAT and PROD use the same host")
        elif item.evidence == "runbook":
            status, note = "drafted", "runbook.md is drafted. A person needs to confirm the owners and alert contacts."
        else:
            status, note = "needs_you", "Only your team can supply this"
        rows.append({"id": item.id, "area": item.area, "requirement": item.requirement, "status": status, "note": note, "page": item.page})
    return rows


def _leaks(cases, evidence):
    """Field names whose real test values show up unmasked in the evidence log."""
    out = set()
    for e in evidence:
        sent = next((c["input"] for c in cases if c["id"] == e["case"]), {})
        for k, v in sent.items():
            if codegen_sensitive(k) and len(str(v)) > 4 and str(v) in json.dumps([e["request"], e["response"]]):
                out.add(k)
        if "uat-test-credential" in json.dumps(e):
            out.add("credentials")
    return sorted(out)


def codegen_sensitive(name):
    low = name.lower()
    return any(w in low for w in ("pan", "mobile", "phone", "name", "birth", "dob", "gst", "aadhaar", "account", "consumer", "email", "address"))


LABEL = {"pass": "Pass", "fail": "Fail", "drafted": "Drafted", "needs_you": "Needs you"}


def write(ws, m, cases, results, rows):
    out = ws / "signoff"
    out.mkdir(exist_ok=True)
    book = Workbook()
    sheet = book.active
    sheet.title = "Sign-off checklist"
    _table(sheet, ["Ref", "Area", "Requirement", "Status", "Evidence", "Spec page"], [7, 18, 48, 12, 60, 10],
           [[r["id"], r["area"], r["requirement"], LABEL[r["status"]], r["note"], r["page"]] for r in rows], f"{m.provider} {m.version}", MOCK_NOTE)
    got = {r["id"]: r for r in results}
    _table(book.create_sheet("UAT cases"), ["Case", "Type", "Title", "Expected", "Got", "Result", "Spec page"], [9, 10, 60, 12, 12, 10, 10],
           [[c["id"], c["kind"].capitalize(), c["title"], c["expect"]["code"] or "Success", "Success" if got[c["id"]]["got"]["ok"] else got[c["id"]]["got"]["code"] or "Error",
             "Pass" if got[c["id"]]["passed"] else "Fail", c["page"]] for c in cases], "UAT cases", MOCK_NOTE)
    book.save(out / "checklist.xlsx")
    with open(out / "evidence.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["case", "time_utc", "method", "path", "http_status", "request_masked", "response_masked"])
        for line in (ws / "uat/evidence.jsonl").read_text().splitlines():
            e = json.loads(line)
            w.writerow([e["case"], e["at"], e["method"], e["path"], e["http_status"], json.dumps(e["request"]), json.dumps(e["response"])])
    (out / "runbook.md").write_text(runbook(m))


def _table(sheet, head, widths, rows, title, note):
    def cell(r, c, value):
        x = sheet.cell(r, c, value)
        if isinstance(value, str):
            x.data_type = "s"  # spec text must never become a formula
        x.alignment = Alignment(wrap_text=True, vertical="top")
        return x

    cell(1, 1, title).font = Font(bold=True, size=14)
    cell(2, 1, note).font = Font(italic=True, color="666666")
    for i, w in ((1, len(head)), (2, len(head))):
        sheet.merge_cells(start_row=i, start_column=1, end_row=i, end_column=w)
    sheet.row_dimensions[2].height = 32
    for c, (h, w) in enumerate(zip(head, widths), 1):
        x = cell(4, c, h)
        x.font, x.fill = Font(bold=True), PatternFill("solid", fgColor="DCCEFF")
        sheet.column_dimensions[x.column_letter].width = w
    for r, row in enumerate(rows, 5):
        for c, v in enumerate(row, 1):
            cell(r, c, v)
    sheet.freeze_panes = "A5"


def runbook(m):
    urls = {e.name: e.base_url for e in m.environments}
    creds = [codegen.env_name("PROD", h) for h in m.auth.credential_headers]
    renew = f"- Access code renewals. Codes last {m.auth.ttl_minutes or 15} minutes, so a spike means the clock or credentials are wrong.\n" if m.auth.kind == "access_code" else ""
    watch = "\n".join(f"| {e.code} | {e.message} | {e.meaning} |".replace("\n", " ") for e in m.errors)
    paths = "\n".join(f"- `{e.method} {e.path}` ({e.name})" for e in m.endpoints)
    return f"""# Go-live runbook: {m.provider}

Drafted by Spec2Prod from {m.title} {m.version}. A person must review it before use.

## Before go-live

- [ ] The UAT cases have passed in the provider's own UAT environment, not only against the mock
- [ ] The provider has confirmed sign-off in writing
- [ ] Production credentials received and stored in your secret manager
- [ ] Production server IP addresses shared with the provider and confirmed as whitelisted
- [ ] Owner and on-call contact named

## Switch to production

1. Set these environment variables from your secret manager: {', '.join(f'`{c}`' for c in creds) or 'none needed'}.
2. Create the client with `Client("PROD")`. It uses `{urls.get('PROD', '')}` instead of `{urls.get('UAT', '')}`.
3. Send one low-risk live request with real consent, and check the response with the provider.
4. Open traffic in steps, for example 5%, 25%, then 100%.

Endpoints in use:

{paths}

## Watch

- Error rate and response time for each endpoint.
{renew}- Any of these codes:

| Code | Message | Meaning |
| --- | --- | --- |
{watch}

## Roll back

1. Stop sending traffic to the client with your feature flag or routing rule.
2. Do not resend requests that have no response until the provider confirms whether they were processed.
3. Tell the provider's integration desk, with times and reference numbers.
4. Fix, re-run the UAT cases, and start again from step 3 of the switch.
"""
