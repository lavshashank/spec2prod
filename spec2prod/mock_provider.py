"""Mock provider, standard library only so it can also run inside the Linux sandbox.

Usage: python mock_provider.py truth.json port-file
"""
import json
import re
import socketserver
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class Mock:
    def __init__(self, truth):
        self.t = truth
        self.live, self.expired, self.seen = set(), set(), set()
        self.issued = 0
        self.lock = threading.Lock()

    def fail(self, code):
        status, message = self.t["errors"].get(code, (400, "Rejected"))
        return status, {"status": "FAILED", "errorCode": code, "errorMessage": message}

    def handle(self, method, path, headers, body):
        t, auth = self.t, self.t["auth"]
        if path == "/__control/expire-codes":
            self.expired |= self.live
            self.live = set()
            return 200, {"ok": True}
        if any(headers.get(h) in (None, "", "INVALID") for h in auth["credentials"]):
            return self.fail(auth["invalid"])
        if auth["path"] and path == auth["path"] and method == "POST":
            self.issued += 1
            code = f"AC-{self.issued:06}"
            self.live.add(code)
            return 200, {auth.get("field", "accessCode"): code, "expiresInSeconds": 900}
        if auth["header"]:
            code = headers.get(auth["header"])
            if code in self.expired:
                return self.fail(auth["expired"])
            if code not in self.live:
                return self.fail(auth["invalid"])
        e = next((e for e in t["endpoints"] if e["path"] == path), None)
        if not e:
            return 404, {"errorCode": "NOT_FOUND", "errorMessage": "Unknown path"}
        for h in e["headers"]:
            if headers.get(h["name"]) != h["value"]:
                return self.fail(h["code"])
        value = {k: str(v) for k, v in body.items() if v is not None} if isinstance(body, dict) else {}
        if any(f["required"] and not value.get(f["name"]) for f in e["fields"]):
            return self.fail(t["missing"])
        for f in e["fields"]:
            if value.get(f["name"]) and not re.fullmatch(f["pattern"], value[f["name"]]):
                return self.fail(f["code"])
        dup, none = t.get("duplicate"), t.get("no_record")
        if dup and value.get(dup["field"]):
            key = (path, value[dup["field"]])
            if key in self.seen:
                return self.fail(dup["code"])
            self.seen.add(key)
        if none and value.get(none["field"]) == none["value"]:
            return self.fail(none["code"])
        return 200, e["response"]


class Server(ThreadingHTTPServer):
    def server_bind(self):
        # The standard version also looks up the host's name, which can hang for half a minute on some networks.
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address


def serve(truth):
    """Start on a free local port. Returns the server; its port is server.server_port."""
    mock = Mock(truth)

    class Handler(BaseHTTPRequestHandler):
        def _go(self):
            raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            try:
                body = json.loads(raw or b"{}")
            except ValueError:
                body = {}
            with mock.lock:
                status, data = mock.handle(self.command, self.path.split("?")[0], self.headers, body)
            out = json.dumps(data).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)

        do_GET = do_POST = do_PUT = _go

        def log_message(self, *args):
            pass

    server = Server(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


if __name__ == "__main__":
    with open(sys.argv[1]) as f:
        running = serve(json.load(f))
    with open(sys.argv[2], "w") as f:
        f.write(str(running.server_port))
    threading.Event().wait()
