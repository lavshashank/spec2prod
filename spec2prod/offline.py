"""The offline engine. Reads specs whose tables use common column names and fixes failures with fixed patterns.

It uses no AI, and the dashboard says so whenever it runs.
"""
import re

from .model import ApiModel, Endpoint, Rule
from .pdf import SpecError

ENDPOINT = re.compile(r"^(GET|POST|PUT)\s+(/\S+)$")
SECTION = re.compile(r"^\d+\.\s+")
TEST_VALUE = re.compile(r"Use (\w+) (\S+) in UAT")
SAMPLE = re.compile(r'"(\w+)":\s*"([^"]*)"')
SET_TABLE = re.compile(r"Set to (\w+) for test and (\w+) for live")
SET_TEXT = re.compile(r"Set (\w+) to (\w+) in UAT and (\w+) in production")

TABLES = {
    ("document", "detail"): "doc", ("environment", "base url"): "env", ("header", "source"): "auth", ("header", "value"): "fixed",
    ("field", "type"): "fields", ("code", "http"): "errors", ("ref", "area"): "checklist",
}


def read(lines) -> ApiModel:
    m = ApiModel()
    rows, samples, texts = [], [], []
    table = endpoint = None
    heading, in_sample = "", False
    for l in lines:
        if l.size < 7.5:
            continue
        text = l.text
        texts.append((l.page, text))
        kind = TABLES.get(tuple(t.lower() for _, t in l.cells[:2]))
        if kind:
            table = (kind, [x for x, _ in l.cells])
            continue
        if l.size > 11:
            table, in_sample = None, text.lower().startswith("sample request")
            hit = ENDPOINT.match(text)
            if hit and "authentication" in heading.lower():
                m.auth.kind, m.auth.code_path, endpoint = "access_code", hit[2], None
            elif hit:
                endpoint = Endpoint(id=ident(heading), name=heading, method=hit[1], path=hit[2], page=l.page)
                m.endpoints.append(endpoint)
            elif SECTION.match(text):
                heading = SECTION.sub("", text)
                if "authentication" in heading.lower():
                    m.auth.page = l.page
            continue
        if table and l.cells[0][0] >= table[1][0] - 1:  # body text starts left of the table and ends it
            kind, xs = table
            cells = [""] * len(xs)
            for x, t in l.cells:
                i = max((i for i, at in enumerate(xs) if x >= at - 2), default=0)
                cells[i] = f"{cells[i]} {t}".strip()
            if not cells[0] and rows and rows[-1][0] == kind:  # wrapped cell
                rows[-1][2][:] = [f"{a} {b}".strip() for a, b in zip(rows[-1][2], cells)]
            else:
                rows.append((kind, l.page, cells, endpoint))
            continue
        table = None
        if in_sample:
            samples += [(k, v, l.page) for k, v in SAMPLE.findall(text)]
    for row in rows:
        add_row(m, *row)
    ttl = re.search(r"expires (\d+) minutes", " ".join(t for _, t in texts))
    m.auth.ttl_minutes = int(ttl[1]) if ttl else None
    if not m.endpoints:
        raise SpecError("The offline engine found no endpoints in this PDF. It only reads specs laid out like the two samples. Connect an AI provider in Connections to read other specs.")
    m.summary = f"{m.title}, with {len(m.endpoints)} endpoints and {len(m.errors)} documented error codes."
    m.questions = questions(m, texts, samples)
    return ApiModel.model_validate(m.model_dump(warnings=False))


def add_row(m, kind, page, c, endpoint):
    if kind == "doc":
        if c[0] in ("Provider", "Title", "Version"):
            setattr(m, c[0].lower(), c[1])
    elif kind == "env":
        m.environments.append({"name": "PROD" if c[0].lower().startswith("prod") else "UAT", "base_url": c[1], "page": page})
    elif kind == "auth":
        if "access code" in c[1].lower():
            m.auth.code_header = c[0]
        else:
            m.auth.credential_headers.append(c[0])
    elif kind == "fixed" and endpoint:
        endpoint.fixed_headers.append({"name": c[0], "value": c[1]})
    elif kind == "fields" and endpoint:
        endpoint.fields.append({"name": c[0], "kind": c[1], "required": c[2].lower().startswith("y"),
                                "max_length": int(c[3]) if c[3].isdigit() else None, "description": c[4], "example": c[5], "page": page})
    elif kind == "errors":
        words = set(re.findall(r"\w+", c[3]))
        field = next((f["name"] for e in m.endpoints for f in e.fields if f["name"] in words), "")
        low = f"{c[2]} {c[3]}".lower()
        trigger = ("auth_expired" if "expired" in low else "missing_field" if "mandatory" in low else "duplicate" if "used before" in low
                   else "no_record" if "no match" in low else "invalid_field" if field
                   else "auth_invalid" if "access code" in low or ("credentials" in low and m.auth.kind == "api_key") else "other")
        value = TEST_VALUE.search(c[3])
        m.errors.append({"code": c[0], "http_status": int(c[1]), "message": c[2], "meaning": c[3], "trigger": trigger, "field": field,
                         "test_value": value[2] if value else "", "page": page})
    elif kind == "checklist":
        low = c[2].lower()
        proof = next((v for k, v in (("positive cases", "positive_tests"), ("negative cases", "negative_tests"), ("masked", "masked_logs"),
                                     ("access code", "access_code_refresh"), ("separate", "separate_environments"), ("rollback", "runbook")) if k in low), "person")
        m.checklist.append({"id": c[0], "area": c[1], "requirement": c[2], "evidence": proof, "page": page})


def ident(name):
    words = [w for w in re.findall(r"[a-z0-9]+", name.lower()) if w not in ("a", "the", "credit")]
    return "_".join(words) or "endpoint"


DATES = {"%d-%m-%Y": ("DD-MM-YYYY", r"\d\d-\d\d-\d{4}"), "%Y-%m-%d": ("YYYY-MM-DD", r"\d{4}-\d\d-\d\d"), "%d%m%Y": ("DDMMYYYY", r"\d{8}")}


def questions(m, texts, samples):
    out = []
    fields = [f for e in m.endpoints for f in e.fields]
    for page, text in texts:  # the field table and a later section give different fixed values
        hit = SET_TEXT.search(text)
        f = hit and next((f for f in fields if f["name"] == hit[1]), None)
        table = f and SET_TABLE.search(f["description"])
        if not table or table.groups() == hit.groups()[1:]:
            continue
        uat, prod = hit[2], hit[3]
        out.append({"field": f["name"], "kind": "constant", "text": f"Which values does {f['name']} take?",
                    "why": f"The field table on page {f['page']} says {table[1]} for test and {table[2]} for live. Page {page} says {uat} in UAT and {prod} in production.",
                    "options": [{"label": f"{uat} in UAT, {prod} in production (page {page})", "value": f"UAT={uat};PROD={prod}"},
                                {"label": f"{table[1]} in UAT, {table[2]} in production (page {f['page']})", "value": f"UAT={table[1]};PROD={table[2]}"}],
                    "suggested": f"UAT={uat};PROD={prod}", "pages": [f["page"], page]})
    seen = set()
    for f in fields:  # a date whose format is only visible in a sample
        if "date" not in f["kind"].lower() or f["example"] or f["name"] in seen:
            continue
        seen.add(f["name"])
        sample = next((s for s in samples if s[0] == f["name"]), None)
        guess = next((k for k, (_, rx) in DATES.items() if sample and re.fullmatch(rx, sample[1])), "%d-%m-%Y")
        shown = f"The sample request on page {sample[2]} shows {sample[1]}." if sample else "No sample shows it."
        out.append({"field": f["name"], "kind": "date_format", "text": f"Which format does {f['name']} take?",
                    "why": f"Page {f['page']} only says \"{f['description']}\". {shown}",
                    "options": [{"label": label, "value": k} for k, (label, _) in DATES.items()],
                    "suggested": guess, "pages": [f["page"]] + ([sample[2]] if sample else [])})
    return [{"id": f"Q{i}", **q} for i, q in enumerate(out, 1)]


def diagnose(m: ApiModel, codes, rules) -> list[Rule]:
    """Look up unexpected error codes in the spec and pick a field rule for each one the patterns recognise."""
    out = []
    for code in sorted(codes):
        e = m.error(code)
        if not e or e.trigger != "invalid_field":
            continue
        q = next((q for q in m.questions if q.field == e.field and q.kind != "note"), None)
        now = next((r for r in rules if r.field == e.field), None)
        if "digits" in e.meaning and "other than" in e.meaning:
            rule, arg = "digits_only", ""
        elif "paise" in e.meaning:
            rule, arg = "to_paise", ""
        elif q:  # the chosen answer was wrong, so fall back to the suggested one, then the rest
            left = [v for v in [q.suggested, *(o.value for o in q.options)] if not now or v != now.arg]
            if not left:
                continue
            rule, arg = q.kind, left[0]
        else:
            continue
        if not now or (now.rule, now.arg) != (rule, arg):
            out.append(Rule(field=e.field, rule=rule, arg=arg, source=f"{code} on spec page {e.page}: {e.meaning}"))
    return out
