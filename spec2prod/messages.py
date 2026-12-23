"""Emails to the provider and updates to the team. Provider emails go only to the address the user typed in."""
import base64
import smtplib
import ssl
import time
from email.message import EmailMessage
from email.utils import parseaddr

import httpx

from . import config, store
from .pdf import SpecError

SMTP = {"gmail": ("smtp.gmail.com", 465), "zoho": ("smtp.zoho.in", 465), "outlook": ("smtp.office365.com", 587)}


def valid_email(s):
    s = (s or "").strip()
    return s if parseaddr(s)[1] == s and s.count("@") == 1 and "." in s.split("@")[1] and not any(c in s for c in "\r\n ,;") else None


# --- connecting -------------------------------------------------------------

def connect_smtp(owner, preset, user, password, host="", port=465):
    """Sign in once to check the details, then save them."""
    if not valid_email(user):
        raise SpecError("Enter a full email address.")
    if preset in SMTP:
        host, port = SMTP[preset]
    elif config.CLOUD or not host or int(port) not in (465, 587):
        raise SpecError("Choose Gmail, Zoho or Outlook.")
    secret = {"type": "smtp", "host": host, "port": int(port), "user": user, "password": password.replace(" ", "") if preset == "gmail" else password}
    try:
        _smtp(secret).quit()
    except smtplib.SMTPAuthenticationError:
        raise SpecError("The mail server refused that address and password. Gmail and Zoho need an app password, not your normal one.") from None
    except (OSError, smtplib.SMTPException):
        raise SpecError(f"Could not reach {host}. Check your connection and try again.") from None
    store.save_connection(owner, "email", user, secret)


def connect_slack(owner, url):
    if not url.startswith("https://hooks.slack.com/services/"):
        raise SpecError("Paste a Slack incoming webhook link. It starts with https://hooks.slack.com/services/.")
    store.save_connection(owner, "slack", "Incoming webhook", {"webhook": url})


# --- writing ----------------------------------------------------------------

def draft(run, audience, kind, subject, body, attachments=(), channel="email", to=None):
    return store.put("message", run["owner"], {
        "run": run["id"], "run_name": run["name"], "audience": audience, "kind": kind, "channel": channel,
        "to": to if to is not None else run["contact_email"], "subject": subject, "body": body, "attachments": list(attachments),
        "status": "draft", "error": "", "created": store.now(), "sent": None}, parent=run["id"])


def provider_email(run, kind, subject, body, attachments=(), auto=True):
    """Draft an email to the provider. Sent straight away only when the user has switched that on."""
    msg = draft(run, "provider", kind, subject, body, attachments)
    if auto and store.settings(run["owner"])["provider_email"] == "auto" and msg["to"] and store.connection(run["owner"], "email"):
        return send(run["owner"], msg["id"]) or msg
    return msg


def team_update(run, title, body):
    """Send to Slack and the team address, whichever are set up. Returns what was sent."""
    owner, out = run["owner"], []
    s = store.settings(owner)
    if store.connection(owner, "slack"):
        out.append(draft(run, "team", "update", title, body, channel="slack", to="Slack"))
    if s["team_email"] and store.connection(owner, "email"):
        out.append(draft(run, "team", "update", title, body, to=s["team_email"]))
    return [send(owner, m["id"]) or m for m in out]


# --- sending ----------------------------------------------------------------

def send(owner, message_id):
    """Send one message once. Claiming it first means a double click cannot send it twice."""
    def claim(m):
        if m["status"] not in ("draft", "failed"):
            return False
        m["status"], m["error"] = "sending", ""

    msg = store.change("message", owner, message_id, claim)
    if not msg:
        return None
    try:
        if msg["channel"] == "slack":
            _slack(owner, msg)
        else:
            _email(owner, msg)
        result = {"status": "sent", "sent": store.now()}
    except SpecError as error:
        result = {"status": "failed", "error": str(error)}
    except (OSError, smtplib.SMTPException, httpx.HTTPError):
        result = {"status": "failed", "error": "The message service did not accept it. Check the connection and try again."}
    return store.change("message", owner, message_id, lambda m: m.update(result))


def _slack(owner, msg):
    secret = store.connection(owner, "slack")
    if not secret:
        raise SpecError("Slack is not connected.")

    def esc(s):
        return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

    r = httpx.post(secret["webhook"], json={"text": f"*{esc(msg['subject'])}*\n{esc(msg['body'])}"}, timeout=15)
    if r.status_code != 200:
        raise SpecError("Slack rejected the message. The webhook may have been removed.")


def _email(owner, msg):
    secret = store.connection(owner, "email")
    if not secret:
        raise SpecError("Email is not connected.")
    if not valid_email(msg["to"]):
        raise SpecError("Add a valid address before sending.")
    e = EmailMessage()
    e["From"], e["To"], e["Subject"] = secret["user"], msg["to"], " ".join(msg["subject"].split())
    e.set_content(msg["body"])
    ws = config.DATA / "runs" / msg["run"]
    for name in msg["attachments"]:
        path = ws / name
        if not path.is_file():
            raise SpecError(f"The attachment {name} is missing.")
        e.add_attachment(path.read_bytes(), maintype="application", subtype="octet-stream", filename=path.name)
    if secret["type"] == "google":
        raw = base64.urlsafe_b64encode(e.as_bytes()).decode()
        r = httpx.post("https://gmail.googleapis.com/gmail/v1/users/me/messages/send", json={"raw": raw},
                       headers={"Authorization": f"Bearer {google_token(owner, secret)}"}, timeout=30)
        if r.status_code != 200:
            raise SpecError("Gmail did not accept the message. Sign in with Google again in Connections.")
        return
    with _smtp(secret) as s:
        s.send_message(e)


def _smtp(secret):
    ctx = ssl.create_default_context()
    if secret["port"] == 465:
        s = smtplib.SMTP_SSL(secret["host"], 465, timeout=20, context=ctx)
    else:
        s = smtplib.SMTP(secret["host"], secret["port"], timeout=20)
        s.starttls(context=ctx)
    s.login(secret["user"], secret["password"])
    return s


def google_token(owner, secret):
    if secret["expires"] > time.time() + 60:
        return secret["access_token"]
    pair = config.oauth("google")
    r = httpx.post("https://oauth2.googleapis.com/token", timeout=15, data={
        "grant_type": "refresh_token", "refresh_token": secret["refresh_token"], "client_id": pair[0], "client_secret": pair[1]}) if pair else None
    if r is None or r.status_code != 200:
        raise SpecError("Your Google sign-in has expired. Sign in again in Connections.")
    data = r.json()
    secret |= {"access_token": data["access_token"], "expires": time.time() + data["expires_in"]}
    store.save_connection(owner, "email", secret["user"], secret)
    return secret["access_token"]


# --- texts ------------------------------------------------------------------

def questions_text(m):
    items = "\n\n".join(f"{i}. {q.text}\n   {q.why}" for i, q in enumerate(m.questions, 1))
    return f"Questions on {m.title} {m.version}", f"Hello,\n\nWe are integrating {m.title} {m.version} and need your confirmation on these points in the document:\n\n{items}\n\nThank you."


def signoff_text(m, rows, results):
    passed = sum(r["passed"] for r in results)
    open_items = "\n".join(f"- {r['id']}: {r['requirement']}" for r in rows if r["status"] != "pass") or "- None"
    return f"Integration test results and checklist: {m.title} {m.version}", (
        f"Hello,\n\nOur client for {m.title} {m.version} is ready for your UAT. Attached are the checklist and masked request and response logs.\n\n"
        f"{passed} of {len(results)} cases pass against a mock we built from your document. They have not yet been run in your UAT environment. "
        f"Please confirm our UAT access so that we can run the same cases there.\n\nItems still open on our side:\n{open_items}\n\nThank you.")


def golive_text(m):
    return f"Production credentials and IP whitelisting: {m.title}", (
        f"Hello,\n\nWe are preparing for production on {m.title} {m.version}. Once UAT sign-off is complete, please share:\n\n"
        "1. The process for issuing production credentials\n2. How to submit our production IP addresses for whitelisting\n"
        "3. The expected lead time\n4. A contact for go-live support\n\nThank you.")
