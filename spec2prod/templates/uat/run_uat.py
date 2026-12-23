"""Runs the UAT cases against the UAT environment and writes results.json and evidence.jsonl.

Never runs against production.
"""
import json
import os
import pathlib
import sys
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from client import Client, ProviderError  # noqa: E402

BASE_URL = os.environ["UAT_BASE_URL"]
CONTROL = os.environ.get("UAT_CONTROL_URL")
EVIDENCE = ROOT / "uat" / "evidence.jsonl"


def attempt(client, case):
    try:
        client.call(case["endpoint"], case["input"])
        return {"ok": True, "code": None}
    except ProviderError as error:
        return {"ok": False, "code": error.code}


def run(case):
    client = Client("UAT", base_url=BASE_URL, evidence_path=str(EVIDENCE))
    client.transport.case_id = case["id"]
    action = case["action"]
    if action == "bad_auth":
        client.use_invalid_credentials()
    if action == "expired":
        client.call(case["endpoint"], case["warmup"])
        urllib.request.urlopen(urllib.request.Request(CONTROL + "/expire-codes", data=b"{}", method="POST"), timeout=5)
    if action == "duplicate":
        attempt(client, case)
    return attempt(client, case)


def main():
    EVIDENCE.write_text("")
    cases = json.loads((ROOT / "uat" / "cases.json").read_text())
    results = []
    for case in cases:
        try:
            got = run(case)
            crash = None
        except ProviderError as error:
            got, crash = {"ok": False, "code": error.code}, None
        except Exception as error:  # a crash is a failed case, not a failed run
            got, crash = {"ok": False, "code": None}, f"{type(error).__name__}: {error}"
        want = case["expect"]
        passed = crash is None and got["ok"] == want["ok"] and (want["ok"] or got["code"] == want["code"])
        results.append({"id": case["id"], "passed": passed, "got": got, "crash": crash})
        shown = "success" if got["ok"] else got["code"] or crash
        print(f"{'PASS' if passed else 'FAIL'} {case['id']} {case['title']} -> {shown}")
    (ROOT / "uat" / "results.json").write_text(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
