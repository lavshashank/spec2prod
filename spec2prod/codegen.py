"""Writes the Python client and the UAT cases from the API model."""
import json
import re
import shutil
from pathlib import Path

from .model import ApiModel, Rule

TEMPLATES = Path(__file__).parent / "templates"
py = repr


def comment(s):
    """Spec text that lands in a comment or docstring must not break out of it."""
    return re.sub(r'[\x00-\x1f\x7f-\x9f\u2028\u2029"\\]', " ", s)


def env_name(env, header):
    return f"{env}_" + re.sub(r"[^A-Z0-9]", "_", header.removeprefix("X-").upper())


def class_name(endpoint_id):
    return "".join(p.capitalize() for p in endpoint_id.split("_")) + "Request"


def write_client(ws: Path, m: ApiModel, rules: list[Rule]):
    shutil.copytree(TEMPLATES / "client", ws / "client", dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(TEMPLATES / "uat", ws / "uat", dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__"))
    c = ws / "client"
    (c / "__init__.py").write_text('from .api import Client\nfrom .errors import ProviderError\n\n__all__ = ["Client", "ProviderError"]\n')
    (c / "config.py").write_text(_config(m))
    (c / "auth.py").write_text(_auth(m))
    (c / "models.py").write_text(_models(m))
    (c / "api.py").write_text(_api(m))
    write_rules(ws, rules)


def write_rules(ws, rules):
    s = '"""Rules for shaping fields before they are sent. The agent patches this file when UAT exposes a rule."""\n\nFIELD_RULES = {\n'
    for r in rules:
        arg = constant_values(r.arg) if r.rule == "constant" else r.arg or None
        s += f"    # {comment(r.source)}\n    {py(r.field)}: {{\"rule\": {py(r.rule)}, \"arg\": {py(arg)}}},\n"
    (ws / "client/rules.py").write_text(s + "}\n")


def constant_values(arg):
    """Parse UAT=T;PROD=L. A bare value applies to both environments."""
    pairs = dict(p.split("=", 1) for p in arg.split(";") if "=" in p)
    pairs = {k.strip(): v.strip() for k, v in pairs.items()}
    return pairs if set(pairs) == {"UAT", "PROD"} else {"UAT": arg.strip(), "PROD": arg.strip()}


def _config(m):
    s = '"""Separate settings for UAT and production. Credentials come from environment variables, never from code."""\nimport os\n\nENVIRONMENTS = {\n'
    for e in m.environments:
        s += f'    {py(e.name)}: {{  # spec page {e.page}\n        "base_url": {py(e.base_url)},\n        "credentials": {{\n'
        s += "".join(f"            {py(h)}: {py(env_name(e.name, h))},\n" for h in m.auth.credential_headers)
        s += "        },\n    },\n"
    return s + '''}


def credentials(env):
    """Header name to value for one environment. Fails early if any are missing."""
    names = ENVIRONMENTS[env]["credentials"]
    missing = [v for v in names.values() if v not in os.environ]
    if missing:
        raise RuntimeError("Set these environment variables: " + ", ".join(missing))
    return {header: os.environ[v] for header, v in names.items()}
'''


def _auth(m):
    if m.auth.kind == "api_key":
        return f'''"""Fixed credentials sent on every request (spec page {m.auth.page})."""


class Auth:
    def __init__(self, transport, credentials):
        self.credentials = credentials

    def headers(self):
        return dict(self.credentials)

    def refresh(self):
        return False  # nothing to refresh

    def invalidate(self):
        self.credentials = {{k: "INVALID" for k in self.credentials}}
'''
    ttl = m.auth.ttl_minutes or 15
    return f'''"""Access code handling (spec page {m.auth.page}). Codes last {ttl} minutes and are renewed one minute early."""
import time

from .errors import ProviderError

CODE_PATH = {py(m.auth.code_path)}
CODE_HEADER = {py(m.auth.code_header)}
CODE_FIELD = {py(m.auth.code_field)}
LIFETIME_SECONDS = {ttl * 60}


class Auth:
    def __init__(self, transport, credentials):
        self.transport = transport
        self.credentials = credentials
        self.code = None
        self.expires_at = 0.0
        self.pinned = False

    def headers(self):
        if not self.pinned and (self.code is None or time.monotonic() >= self.expires_at):
            self._fetch()
        return {{**self.credentials, CODE_HEADER: self.code}}

    def refresh(self):
        """Get a new code after the provider rejects the old one as expired."""
        if self.pinned:
            return False
        self._fetch()
        return True

    def invalidate(self):
        self.code, self.pinned = "INVALID", True

    def _fetch(self):
        status, data = self.transport.send("POST", CODE_PATH, self.credentials, {{}})
        if status != 200 or CODE_FIELD not in data:
            raise ProviderError(data.get("errorCode"), data.get("errorMessage"), status)
        self.code = data[CODE_FIELD]
        self.expires_at = time.monotonic() + LIFETIME_SECONDS - 60
'''


def _models(m):
    s = '"""Typed requests, one per endpoint. Field names match the spec exactly."""\nfrom dataclasses import dataclass\nfrom typing import Optional\n'
    for e in m.endpoints:
        s += f'\n\n@dataclass\nclass {class_name(e.id)}:\n    """{comment(e.name)} (spec page {e.page})."""\n\n'
        # Dataclass fields without defaults must come first.
        s += "".join(f"    {f.name}: str  # {comment(f.description)}\n" for f in e.fields if f.required)
        s += "".join(f"    {f.name}: Optional[str] = None  # {comment(f.description)}\n" for f in e.fields if not f.required)
    return s


def _api(m):
    classes = [class_name(e.id) for e in m.endpoints]
    s = f'''"""Client for {comment(m.provider)} {comment(m.version)}. Generated by Spec2Prod."""
from dataclasses import asdict

from .auth import Auth
from .config import ENVIRONMENTS, credentials
from .errors import ProviderError
from .http import Transport
from .models import {", ".join(classes)}
from .normalise import normalise

ENDPOINTS = {{
'''
    for e in m.endpoints:
        s += f'''    {py(e.id)}: {{  # spec page {e.page}
        "method": {py(e.method)}, "path": {py(e.path)},
        "headers": {py({h.name: h.value for h in e.fixed_headers})},
        "fields": {py([f.name for f in e.fields])},
    }},
'''
    expired = m.by_trigger("auth_expired")
    s += f'''}}

EXPIRED_CODE = {py(expired.code if expired else None)}


class Client:
    def __init__(self, env, base_url=None, evidence_path=None):
        self.env = env
        self.transport = Transport(base_url or ENVIRONMENTS[env]["base_url"], evidence_path=evidence_path)
        self.auth = Auth(self.transport, credentials(env))

    def call(self, endpoint, payload):
        spec = ENDPOINTS[endpoint]
        body = normalise(payload, spec["fields"], self.env)
        status, data = self._send(spec, body)
        if EXPIRED_CODE and data.get("errorCode") == EXPIRED_CODE and self.auth.refresh():
            status, data = self._send(spec, body)
        if status >= 400:
            raise ProviderError(data.get("errorCode"), data.get("errorMessage"), status)
        return data

    def _send(self, spec, body):
        # Not retried automatically: a lost response could mean the provider already acted on the request.
        headers = {{**self.auth.headers(), **spec["headers"]}}
        return self.transport.send(spec["method"], spec["path"], headers, body, retry=False)

    def use_invalid_credentials(self):
        """For UAT only: makes the next call fail authentication."""
        self.auth.invalidate()
'''
    for e, c in zip(m.endpoints, classes):
        s += f'\n    def {e.id}(self, request: {c}) -> dict:\n        """{comment(e.name)} (spec page {e.page})."""\n        return self.call({py(e.id)}, asdict(request))\n'
    return s


def uat_cases(m: ApiModel, rules: list[Rule]) -> list[dict]:
    """Positive and negative cases for every endpoint and documented error code."""
    cases, counter = [], 0
    dup = m.by_trigger("duplicate")
    unique = dup.field if dup else ""
    fixed = {r.field for r in rules if r.rule == "constant"}

    def values(e):
        nonlocal counter
        counter += 1
        return {f.name: f"UAT{counter:06}" if f.name == unique else f.example or ("1990-08-15" if "date" in f.kind.lower() else "TEST") for f in e.fields}

    def add(e, title, payload, code=None, action="call", warmup=None):
        cases.append({"id": f"UAT-{len(cases) + 1:02}", "endpoint": e.id, "title": title, "kind": "negative" if code else "positive", "action": action,
                      "input": payload, "warmup": warmup, "page": code.page if code else e.page, "expect": {"ok": not code, "code": code.code if code else None}})

    for e in m.endpoints:
        add(e, f"{e.name}: valid request succeeds", values(e))
    first = m.endpoints[0]
    if m.auth.kind == "access_code" and m.by_trigger("auth_expired"):
        add(first, "Expired access code is renewed and the call succeeds", values(first), action="expired", warmup=values(first))
    if bad := m.by_trigger("auth_invalid"):
        add(first, "Invalid credentials are rejected", values(first), bad, "bad_auth")
    if missing := m.by_trigger("missing_field"):
        for e in m.endpoints:
            f = next((f for f in reversed(e.fields) if f.required and f.name != unique and f.name not in fixed), None)
            if f:
                payload = values(e)
                del payload[f.name]
                add(e, f"{e.name}: missing {f.name} is rejected", payload, missing)
    for c in m.errors:
        e = next((e for e in m.endpoints if any(f.name == c.field for f in e.fields)), None)
        if not e:
            continue
        if c.trigger == "invalid_field" and c.field not in fixed:
            add(e, f"{c.message}: {c.field} with a bad value", values(e) | {c.field: "@@@@"}, c)
        elif c.trigger == "duplicate":
            add(e, f"{c.message}: same {c.field} sent twice", values(e), c, "duplicate")
        elif c.trigger == "no_record" and c.test_value:
            add(e, f"{c.message}: {c.field} set to the spec's test value", values(e) | {c.field: c.test_value}, c)
    return cases


def write_cases(ws, cases):
    (ws / "uat/cases.json").write_text(json.dumps(cases, indent=2))
