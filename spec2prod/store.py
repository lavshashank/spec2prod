"""SQLite storage. Every record is a JSON document with a kind, an owner and an increasing sequence number."""
import json
import os
import secrets
import sqlite3
import threading
from datetime import datetime, timezone

from cryptography.fernet import Fernet

from . import config

_lock = threading.RLock()
_db = None
_fernet = None


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def new_id():
    return secrets.token_hex(6)


def db():
    global _db
    with _lock:
        if _db is None:
            config.DATA.mkdir(parents=True, exist_ok=True)
            _db = sqlite3.connect(config.DATA / "spec2prod.db", check_same_thread=False, isolation_level=None)
            _db.execute("PRAGMA journal_mode=WAL")
            _db.execute("CREATE TABLE IF NOT EXISTS docs (seq INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT, id TEXT, owner TEXT, parent TEXT, data TEXT, UNIQUE(kind, id))")
            _db.execute("CREATE INDEX IF NOT EXISTS by_owner ON docs (kind, owner, parent)")
        return _db


def put(kind, owner, data, id=None, parent=""):
    """Insert or replace one document. Keeps its place in the order when it already exists."""
    id = id or new_id()
    data = {**data, "id": id}
    with _lock:
        db().execute("INSERT INTO docs (kind, id, owner, parent, data) VALUES (?,?,?,?,?) ON CONFLICT(kind, id) DO UPDATE SET data = excluded.data WHERE owner = excluded.owner",
                     (kind, id, owner, parent, json.dumps(data)))
    return data


def get(kind, owner, id):
    with _lock:
        row = db().execute("SELECT data FROM docs WHERE kind=? AND id=? AND owner=?", (kind, id, owner)).fetchone()
    return json.loads(row[0]) if row else None


def find(kind, owner=None, parent=None):
    sql, args = "SELECT data FROM docs WHERE kind=?", [kind]
    if owner is not None:
        sql, args = sql + " AND owner=?", [*args, owner]
    if parent is not None:
        sql, args = sql + " AND parent=?", [*args, parent]
    with _lock:
        return [json.loads(r[0]) for r in db().execute(sql + " ORDER BY seq", args)]


def owned(kind):
    """Every document of a kind with its owner, for the admin area."""
    with _lock:
        return [(o, json.loads(d)) for o, d in db().execute("SELECT owner, data FROM docs WHERE kind=? ORDER BY seq", (kind,))]


def change(kind, owner, id, fn):
    """Read, change and write one document as a single step. `fn` edits it in place; returning False leaves it alone."""
    with _lock:
        data = get(kind, owner, id)
        if data is None or fn(data) is False:
            return None
        return put(kind, owner, data, id)


def delete(kind, owner, id=None, parent=None):
    sql, args = "DELETE FROM docs WHERE kind=? AND owner=?", [kind, owner]
    if id is not None:
        sql, args = sql + " AND id=?", [*args, id]
    if parent is not None:
        sql, args = sql + " AND parent=?", [*args, parent]
    with _lock:
        return db().execute(sql, args).rowcount


def forget(owner):
    """Delete every document a person owns."""
    if not owner:
        raise ValueError("Shared records have no owner.")
    with _lock:
        db().execute("DELETE FROM docs WHERE owner=?", (owner,))


def _cipher():
    global _fernet
    with _lock:
        if _fernet is None:
            key = os.environ.get("SPEC2PROD_SECRET_KEY")
            if not key:
                path = config.DATA / "secret.key"
                config.DATA.mkdir(parents=True, exist_ok=True)
                if not path.exists():
                    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                    with os.fdopen(fd, "wb") as f:
                        f.write(Fernet.generate_key())
                key = path.read_bytes()
            _fernet = Fernet(key)
        return _fernet


def save_connection(owner, kind, label, secret):
    """Store a sign-in. The secret part is encrypted; the label is what the dashboard shows."""
    return put("connection", owner, {"kind": kind, "label": label, "secret": _cipher().encrypt(json.dumps(secret).encode()).decode(), "at": now()}, f"{owner}:{kind}")


def connection(owner, kind):
    """The stored secret, or None."""
    c = get("connection", owner, f"{owner}:{kind}")
    return json.loads(_cipher().decrypt(c["secret"].encode())) if c else None


def connections(owner):
    return {c["kind"]: {"label": c["label"], "at": c["at"]} for c in find("connection", owner)}


def record_usage(owner, provider, model, task, sent, received):
    put("usage", owner, {"provider": provider, "model": model, "task": task, "input": sent, "output": received, "at": now()})


def site():
    """Settings an admin controls for everyone."""
    return {"paused": False, "signups": True, "runs_per_day": config.RUNS_PER_DAY, "notice": "", **(get("site", "", "site") or {})}


DEFAULTS = {"provider_email": "ask", "team_updates": True, "team_email": ""}


def settings(owner):
    return {**DEFAULTS, **(get("settings", owner, owner) or {})}
