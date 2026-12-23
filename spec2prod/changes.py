"""Compares two versions of a provider's spec, using the API models read from each."""
import difflib

from .model import ApiModel


def _same(a, b):
    return " ".join(str(a).lower().split()).rstrip(".") == " ".join(str(b).lower().split()).rstrip(".")


def _need(f):
    return "mandatory" if f.required else "optional"


def compare(old: ApiModel, new: ApiModel) -> list[dict]:
    """What changed, most urgent first. `breaking` means the existing client can stop working."""
    out = []

    def add(kind, area, name, detail, breaking, page=0, where=""):
        out.append({"kind": kind, "area": area, "name": name, "detail": detail, "breaking": breaking, "page": page, "where": where})

    for e in new.environments:
        was = next((x for x in old.environments if x.name == e.name), None)
        if was and was.base_url.rstrip("/") != e.base_url.rstrip("/"):
            add("changed", "Address", e.name, f"{was.base_url} is now {e.base_url}", True, e.page)
    a, b = old.auth, new.auth
    for what, x, y in (("Sign-in type", a.kind, b.kind), ("Access code path", a.code_path, b.code_path), ("Access code header", a.code_header, b.code_header),
                       ("Credential headers", ", ".join(sorted(a.credential_headers)), ", ".join(sorted(b.credential_headers)))):
        if not _same(x, y):
            add("changed", "Sign-in", what, f"{x or 'None'} is now {y or 'none'}", True, b.page)
    if a.ttl_minutes and b.ttl_minutes and a.ttl_minutes != b.ttl_minutes:
        add("changed", "Sign-in", "Access code lifetime", f"{a.ttl_minutes} minutes is now {b.ttl_minutes}", b.ttl_minutes < a.ttl_minutes, b.page)

    left = list(old.endpoints)
    pairs = []
    for match in (lambda x, y: (x.method, x.path) == (y.method, y.path), lambda x, y: x.id == y.id):
        for e in new.endpoints:
            if not any(e is n for _, n in pairs) and (was := next((x for x in left if match(x, e)), None)):
                left.remove(was)
                pairs.append((was, e))
    for e in new.endpoints:
        was = next((o for o, n in pairs if n is e), None)
        if not was:
            add("added", "Endpoint", e.name, f"{e.method} {e.path}", False, e.page)
            continue
        if (was.method, was.path) != (e.method, e.path):
            add("changed", "Endpoint", e.name, f"{was.method} {was.path} is now {e.method} {e.path}", True, e.page)
        x, y = ({h.name: h.value for h in v.fixed_headers} for v in (was, e))
        for h in sorted(x.keys() | y.keys()):
            if x.get(h) != y.get(h):
                add("changed" if h in x and h in y else "added" if h in y else "removed", "Header", h, f"{x.get(h, 'Not sent')} is now {y.get(h, 'not sent')}", True, e.page, e.name)
        before, after = {f.name: f for f in was.fields}, {f.name: f for f in e.fields}
        for f in e.fields:
            if f.name not in before:
                add("added", "Field", f.name, f"New {_need(f)} field: {f.description}", f.required, f.page, e.name)
                continue
            p, said, breaks = before[f.name], [], False
            if p.required != f.required:
                said.append(f"{_need(p)} is now {_need(f)}")
                breaks |= f.required
            if p.max_length != f.max_length:
                said.append(f"length {p.max_length or 'not given'} is now {f.max_length or 'not given'}")
                breaks |= bool(f.max_length and (not p.max_length or f.max_length < p.max_length))
            if not _same(p.kind, f.kind):
                said.append(f"type {p.kind} is now {f.kind}")
                breaks = True
            if said:
                s = "; ".join(said)
                add("changed", "Field", f.name, s[0].upper() + s[1:], breaks, f.page, e.name)
        for f in was.fields:
            if f.name not in after:
                add("removed", "Field", f.name, "No longer in the spec", True, e.page, e.name)
    for e in left:
        add("removed", "Endpoint", e.name, f"{e.method} {e.path} is no longer in the spec", True)

    for q in new.questions:  # a rule that is only implied, such as a date format, shows up as a different suggestion
        was = next((x for x in old.questions if x.field == q.field and x.kind == q.kind and q.kind != "note"), None)
        if was and was.suggested != q.suggested:
            label = {o.value: o.label for o in [*was.options, *q.options]}
            add("changed", "Format", q.field, f"{label.get(was.suggested, was.suggested)} looks to be {label.get(q.suggested, q.suggested)} now", True, q.pages[-1] if q.pages else 0)

    for e in new.errors:
        was = old.error(e.code)
        if not was:
            add("added", "Error code", e.code, f"{e.message}: {e.meaning}", False, e.page)
        elif was.http_status != e.http_status or not _same(was.meaning, e.meaning) or not _same(was.message, e.message):
            parts = [(f"HTTP {was.http_status}", f"HTTP {e.http_status}"), (was.message, e.message), (was.meaning, e.meaning)]
            add("changed", "Error code", e.code, "; ".join(f"\"{x}\" is now \"{y}\"" for x, y in parts if not _same(x, y)), was.http_status != e.http_status, e.page)
    for e in old.errors:
        if not new.error(e.code):
            add("removed", "Error code", e.code, e.message, False)
    was_items = {c.id: c for c in old.checklist}
    for c in new.checklist:
        if c.id not in was_items:
            add("added", "Checklist", c.id, c.requirement, False, c.page)
        elif not _same(was_items[c.id].requirement, c.requirement):
            add("changed", "Checklist", c.id, f"{was_items[c.id].requirement} is now {c.requirement}", False, c.page)
    for c in old.checklist:
        if not any(c.id == n.id for n in new.checklist):
            add("removed", "Checklist", c.id, c.requirement, False)
    return sorted(out, key=lambda c: not c["breaking"])


def carried_answers(old: ApiModel, answers, new: ApiModel) -> dict:
    """Earlier answers that still hold: the same question, with the same evidence behind the suggestion."""
    out = {}
    for q in new.questions:
        was = next((x for x in old.questions if x.field == q.field and x.kind == q.kind and (q.kind != "note" or _same(x.text, q.text))), None)
        a = answers.get(was.id) if was and was.suggested == q.suggested else None
        if a and (q.kind == "note" or a in [o.value for o in q.options]):
            out[q.id] = a
    return out


def carried_rules(old: ApiModel, rules, new: ApiModel) -> list[dict]:
    """Earlier field rules, except where the field itself changed. Rules that came from answers are handled as answers."""
    def shape(m, name):
        return {(f.kind.lower(), f.max_length) for e in m.endpoints for f in e.fields if f.name == name}

    asked = {q.field for q in [*old.questions, *new.questions] if q.kind != "note"}
    return [r for r in rules if r["field"] not in asked and shape(new, r["field"]) and shape(old, r["field"]) == shape(new, r["field"])]


def code(before, after) -> list[dict]:
    """Differences between two generated clients, file by file."""
    out = []
    names = {p.name for d in (before, after) for p in d.glob("*.py")}
    for name in sorted(names):
        x, y = ((d / name).read_text() if (d / name).exists() else "" for d in (before, after))
        if x != y:
            lines = list(difflib.unified_diff(x.splitlines(True), y.splitlines(True), f"a/client/{name}", f"b/client/{name}"))
            out.append({"file": f"client/{name}", "diff": "".join(lines), "added": sum(l[0] == "+" and l[:3] != "+++" for l in lines), "removed": sum(l[0] == "-" and l[:3] != "---" for l in lines)})
    return out


def text(items) -> str:
    """For the pull request."""
    return "\n".join(f"- {'**Breaking** ' if c['breaking'] else ''}{c['area']} `{c['name']}`{' in ' + c['where'] if c['where'] else ''} {c['kind']}: {c['detail']}" for c in items)
