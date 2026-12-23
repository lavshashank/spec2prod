"""The legal rules behind an integration, and whether the provider's spec mentions them.

India comes from rulebook.py and needs no AI. A connected AI provider then checks those against the spec and looks for more, in any country.
"""
import json
import logging
import re
import threading
from urllib.parse import quote_plus, urlsplit

from anthropic import beta_tool

from . import claude, config, providers, store
from .pdf import SpecError
from .rulebook import CHECKED, INDIA, KINDS, RULES

log = logging.getLogger("spec2prod")
MENTIONS = ("named", "covered", "missing")
SHOWN = ("id", "title", "authority", "reference", "status", "url", "who", "points", "note")
COUNTRY = re.compile(r"[^\W\d_][^\W\d_ .,'()-]*(?:[ .,'()-]+[^\W\d_]+)*[.)]?")


def _pages(run):
    path = config.DATA / "runs" / run["id"] / "spec.json"
    return json.loads(path.read_text()) if path.exists() else []


def kinds_of(pages):
    text = "\n".join(pages)
    return [k for k, (_, sure, several) in KINDS.items() if re.search(sure, text, re.I) or (several and len(re.findall(several, text, re.I)) > 2)]


def _where(pattern, pages):
    return [i for i, p in enumerate(pages, 1) if re.search(pattern, " ".join(p.split()), re.I)][:6]


def from_rulebook(kinds, pages):
    out = []
    for r in RULES:
        if "all" not in r["kinds"] and not set(r["kinds"]) & set(kinds):
            continue
        named, topic = _where(r["names"], pages), _where(r["topics"], pages)
        out.append({k: r.get(k, "") for k in SHOWN} | {"mention": "named" if named else "covered" if topic else "missing", "pages": named or topic, "why": "", "source": "rulebook"})
    return out


def check(run, country=None):
    """Find the rules for a run and save them. Quick, and needs no AI."""
    pages = _pages(run)
    old = store.get("policy", run["owner"], run["id"]) or {}
    if country is None:
        before = store.get("policy", run["owner"], run["previous"]) if run.get("previous") else None
        country = old.get("country") or (before or {}).get("country") or ("India" if len(re.findall(INDIA, "\n".join(pages), re.I)) > 1 else "")
    kinds = kinds_of(pages)
    same = country == old.get("country")
    doc = {"country": country, "kinds": kinds, "items": from_rulebook(kinds, pages) if country == "India" else [], "found": old.get("found", []) if same else [], "judged": old.get("judged", {}) if same else {},
           "status": "ready", "error": "", "searched": old.get("searched") if same else None, "checked": CHECKED, "job": ""}
    return store.put("policy", run["owner"], doc, run["id"], parent=run["id"])


def view(run):
    """What the dashboard shows, or None before the spec has been read."""
    if not run["model"]:
        return None
    doc = store.get("policy", run["owner"], run["id"])
    if not doc or (doc["checked"] != CHECKED and doc["status"] != "searching"):
        doc = check(run)
    items = [i | doc["judged"].get(i["id"], {}) for i in doc["items"]] + doc["found"]
    items.sort(key=lambda i: MENTIONS[::-1].index(i["mention"]))
    return {k: doc[k] for k in ("country", "status", "error", "searched", "checked")} | {"kinds": [KINDS[k][0] for k in doc["kinds"]], "items": items}


def search(run, country=None):
    """Start the AI's search in the background, so that the integration itself does not wait for it."""
    c = claude.client(run["owner"])
    now = store.get("policy", run["owner"], run["id"])
    if now and now["status"] == "searching":
        raise SpecError("A search is already running.")
    if country is not None:
        country = " ".join(country.split())
        if country and (len(country) > 60 or not COUNTRY.fullmatch(country)):
            raise SpecError("Choose a country from the list.")
    check(run, country)
    write(run)
    if not c:
        return False
    job = store.new_id()
    store.change("policy", run["owner"], run["id"], lambda d: d.update(status="searching", job=job))
    threading.Thread(target=_work, args=(run, job), daemon=True).start()
    return True


def start(run):
    """Search after the spec is read. A search still running from an earlier try is left alone."""
    now = store.get("policy", run["owner"], run["id"])
    if not now or now["status"] != "searching":
        search(run)


def _work(run, job):
    def save(**new):
        # A newer search or a deleted integration makes this one's result worthless.
        return store.change("policy", run["owner"], run["id"], lambda d: False if d["job"] != job else d.update(new, job=""))

    try:
        save(status="ready", error="", searched=store.now(), **_ask(run))
        write(run)
    except SpecError as error:
        save(status="ready", error=str(error))
    except Exception:
        log.exception("policy search for run %s failed", run["id"])
        save(status="ready", error="The search stopped because of a problem inside Spec2Prod. Try again.")


def resume_interrupted():
    for owner, d in store.owned("policy"):
        if d["status"] == "searching":
            store.put("policy", owner, d | {"status": "ready", "job": "", "error": "Spec2Prod was closed during the search. Try again."}, d["id"])


FIND = """You find the laws, regulations and regulator's directions that apply to a company integrating with the API in this specification, in one country. An engineer and their compliance team will read your list.

- First judge every rule already listed, with judge_policy: does the spec name it, cover its subject without naming it, or not mention it?
- Then add rules that apply and are not listed, with add_policy, whether or not the spec mentions them. Think of the sector's own regulator, payments, credit data, identity checks, personal data, security incidents, where data is stored, outsourcing and record keeping. Add only rules that clearly apply, 10 at most. Do not add a rule that is already listed under another name.
- Prefer rules in force today. If one has been replaced, add its replacement. If one starts later, say when.
- Say what each rule asks of this integration in plain words. Leave out what you are not sure of.
- If no country is given, work it out from the spec and call set_country first. If the spec does not show one, do not add anything and say so.
- Finish with one sentence.
"""
WEB = """- Search the web for each rule before you add it, starting with the regulator's or government's own site, and use the address of a page you found. Search for laws and topics only: never put the provider's name, addresses, ids or other text from the spec in a search.
"""
MEMORY = """- You cannot search the web here, so add only rules you know well, and leave the link empty. The reader is told that these are unchecked.
"""


def _ask(run):
    pages, doc = _pages(run), store.get("policy", run["owner"], run["id"])
    c = claude.client(run["owner"])
    web = not isinstance(c, providers.Client)
    seen, found, judged, state = set(), [], dict(doc["judged"]), {"country": doc["country"]}

    def cited(text):
        return sorted({int(n) for n in re.findall(r"\d+", text)} & set(range(1, len(pages) + 1)))[:6]

    def mention(value, text):
        if value not in MENTIONS:
            raise ValueError("mention must be named, covered or missing.")
        at = cited(text)
        if value != "missing" and not at:
            raise ValueError("Give the spec pages that mention it.")
        return {"mention": value, "pages": [] if value == "missing" else at}

    @beta_tool
    def set_country(country: str) -> str:
        """Save the country the spec is for. Only when none is given.

        Args:
            country: Its usual English name.
        """
        if state["country"]:
            raise ValueError(f"The country is already {state['country']}.")
        if len(country) > 60 or not COUNTRY.fullmatch(country.strip()):
            raise ValueError("Give the country's name only.")
        state["country"] = country.strip()
        return "Saved."

    @beta_tool
    def judge_policy(id: str, mention_in_spec: str, spec_pages: str, reason: str) -> str:
        """Say whether the spec mentions a rule that is already listed.

        Args:
            id: The rule's id from the list.
            mention_in_spec: named, covered or missing.
            spec_pages: Page numbers separated by commas, or empty for missing.
            reason: One short sentence on what the spec says or leaves out.
        """
        if id not in {i["id"] for i in doc["items"]}:
            raise ValueError("No listed rule has that id.")
        judged[id] = mention(mention_in_spec, spec_pages) | {"why": reason[:300]}
        return "Saved."

    @beta_tool
    def add_policy(title: str, authority: str, reference: str, status: str, link: str, who: str, requirements: str, mention_in_spec: str, spec_pages: str, reason: str) -> str:
        """Add one rule that applies to this integration.

        Args:
            title: The rule's official name.
            authority: Who issued it.
            reference: Its number, sections or date.
            status: Whether it is in force, and from when.
            link: The page you read it on, or empty if you cannot search.
            who: Who it applies to, in one sentence.
            requirements: One to four things it asks for, one per line.
            mention_in_spec: named, covered or missing.
            spec_pages: Page numbers separated by commas, or empty for missing.
            reason: One short sentence on what the spec says or leaves out.
        """
        if not state["country"]:
            raise ValueError("Set the country first.")
        if len(found) >= 10:
            raise ValueError("That is enough rules. Finish now.")
        have = {i["title"].lower() for i in doc["items"] + found}
        points = [p.strip(" -•\t")[:300] for p in requirements.splitlines() if p.strip(" -•\t")][:4]
        if not title.strip() or not points:
            raise ValueError("A rule needs a title and at least one requirement.")
        if title.strip().lower() in have:
            raise ValueError("That rule is already listed.")
        if web and (link not in seen or urlsplit(link).scheme != "https"):
            raise ValueError("The link must be an https page from your search results. Search for this rule first.")
        found.append({"id": f"found-{len(found) + 1}", "title": title.strip()[:200], "authority": authority[:120], "reference": reference[:160], "status": status[:160],
                      "url": link if web else f"https://www.google.com/search?q={quote_plus(title.strip()[:200] + ' ' + state['country'])}", "who": who[:300], "points": points, "note": "",
                      "source": "web" if web else "memory", "why": reason[:300], **mention(mention_in_spec, spec_pages)})
        return "Added."

    listed = [{"id": i["id"], "title": i["title"], "asks": i["points"]} for i in doc["items"]]
    spec = "\n\n".join(f"--- Page {i} ---\n{p}" for i, p in enumerate(pages, 1))[:200_000]
    prompt = f"Country: {state['country'] or 'not given'}\n\nRules already listed:\n{json.dumps(listed, ensure_ascii=False)}\n\nThe specification:\n{spec}"
    extra = {"server": [{"type": "web_search_20250305", "name": "web_search", "max_uses": 12}], "seen": seen} if web else {}
    done = claude._loop(c, "policies", FIND + (WEB if web else MEMORY) + "- " + claude.UNTRUSTED, [{"role": "user", "content": prompt}], [set_country, judge_policy, add_policy], turns=30, effort="medium", **extra)
    if not state["country"]:
        raise SpecError("The spec does not say which country it is for. Choose one and search again.")
    if not done and not found and not judged:
        raise SpecError("The search ended before it found anything. Try again.")
    if state["country"] == "India" and not doc["items"]:  # the country only became known now
        doc["items"] = from_rulebook(doc["kinds"], pages)
        names = {i["title"].lower() for i in doc["items"]}
        found = [f for f in found if f["title"].lower() not in names]
    return {"country": state["country"], "items": doc["items"], "found": found, "judged": judged}


SAID = {"named": "Named in the spec", "covered": "Subject covered, rule not named", "missing": "Not in the spec"}


def write(run):
    """Put the list in the sign-off pack, once there is one."""
    pack = config.DATA / "runs" / run["id"] / "signoff"
    if pack.is_dir():
        (pack / "policies.md").write_text(report(run))


def report(run):
    v = view(run)
    out = [f"# Policies for {run['name']}", "", f"Country: {v['country'] or 'not chosen'}. {len(v['items'])} policies. This is a starting list for your compliance team, not legal advice.", ""]
    for i in v["items"]:
        source = {"rulebook": f"Read on {CHECKED}", "web": "Found by web search", "memory": "From the AI's memory, not checked"}[i["source"]]
        out += [f"## {i['title']}", "", f"{i['authority']}. {i['reference']}. {i['status']}.", "", f"**{SAID[i['mention']]}**" + (f" (page {', '.join(map(str, i['pages']))})" if i["pages"] else "") + (f". {i['why']}" if i["why"] else ""), "",
                f"Applies to: {i['who']}", "", *[f"- [ ] {p}" for p in i["points"]], "", f"Source: {i['url'] if i['source'] != 'memory' else 'none'} ({source})" + (f" {i['note']}" if i["note"] else ""), ""]
    return "\n".join(out)
