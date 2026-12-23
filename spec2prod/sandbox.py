"""Runs the generated client where it can reach only the mock provider and write only to its own folder.

macOS uses sandbox-exec. Linux (the cloud version) uses bubblewrap with no network, and the mock runs inside with it.
Anywhere else nothing is run.
"""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from . import codegen, mock_provider
from .model import ApiModel

HERE = Path(__file__).parent


class SandboxError(Exception):
    pass


def kind():
    if sys.platform == "darwin" and Path("/usr/bin/sandbox-exec").exists():
        return "macos"
    if sys.platform == "linux" and shutil.which("bwrap"):
        return "bubblewrap"
    return None


def truth_for(m: ApiModel):
    """The rules the mock enforces, and whether they are independent of our own reading of the spec."""
    known = [t for t in (json.loads(p.read_text()) for p in (HERE / "specs").glob("*.provider.json")) if t["provider"] == m.provider]
    if known:  # the file without a version covers the first one
        return next((t for t in known if t.get("version") == m.version.lower().lstrip("v ")), None) or next(t for t in known if "version" not in t), True

    def code(trigger):
        e = m.by_trigger(trigger)
        return e.code if e else ""

    def about(trigger):
        e = m.by_trigger(trigger)
        return e if e and e.field else None

    missing, dup, none = code("missing_field"), about("duplicate"), about("no_record")
    invalid = {e.field: e.code for e in m.errors if e.trigger == "invalid_field"}
    return {
        "provider": m.provider, "missing": missing,
        "auth": {"path": m.auth.code_path, "header": m.auth.code_header, "field": m.auth.code_field, "credentials": m.auth.credential_headers,
                 "invalid": code("auth_invalid"), "expired": code("auth_expired")},
        "duplicate": dup and {"field": dup.field, "code": dup.code},
        "no_record": {"field": none.field, "value": none.test_value, "code": none.code} if none and none.test_value else None,
        "errors": {e.code: [e.http_status, e.message] for e in m.errors},
        "endpoints": [{"path": e.path, "headers": [{"name": h.name, "value": h.value, "code": missing} for h in e.fixed_headers],
                       "fields": [{"name": f.name, "required": f.required, "pattern": "[^@]+", "code": invalid.get(f.name, missing)} for f in e.fields],
                       "response": {"status": "SUCCESS"}} for e in m.endpoints],
    }, False


def run_uat(ws: Path, m: ApiModel, timeout=90):
    """Run every UAT case. Returns (results, log)."""
    which = kind()
    if not which:
        raise SandboxError("Generated code only runs inside a sandbox, and this computer has none that Spec2Prod supports. Nothing was run. Use the cloud version for this step.")
    ws = ws.resolve()
    truth, _ = truth_for(m)
    results, log_file = ws / "uat/results.json", ws / "uat/run.log"
    results.unlink(missing_ok=True)
    env = {"PATH": "/usr/bin:/bin", **{codegen.env_name("UAT", h): "uat-test-credential" for h in m.auth.credential_headers}}
    server = None
    if which == "macos":
        # Ask for the real path: the /usr/bin/python3 shortcut tries to write a cache, which the sandbox blocks.
        found = subprocess.run(["/usr/bin/xcrun", "--find", "python3"], capture_output=True, text=True)
        if found.returncode:
            raise SandboxError("Running the tests needs Apple's command line tools. Install them with xcode-select --install, then retry.")
        server = mock_provider.serve(truth)
        base = f"http://localhost:{server.server_port}"
        env |= {"UAT_BASE_URL": base, "UAT_CONTROL_URL": base + "/__control"}
        cmd = ["/usr/bin/sandbox-exec", "-p", _mac_profile(ws, server.server_port), found.stdout.strip(), "-B", "-I", "uat/run_uat.py"]
    else:
        (ws / ".mock").mkdir(exist_ok=True)
        (ws / ".mock/truth.json").write_text(json.dumps(truth))
        ro = [a for p in ("/usr", "/lib", "/lib64", "/bin", "/etc/alternatives") if os.path.exists(p) for a in ("--ro-bind", p, p)]
        cmd = ["bwrap", "--unshare-all", "--die-with-parent", "--new-session", *ro, "--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp",
               "--bind", str(ws), "/work", "--ro-bind", str(HERE / "mock_provider.py"), "/mock_provider.py",
               "--ro-bind", str(HERE / "sandbox_entry.py"), "/entry.py", "--chdir", "/work", "/usr/bin/python3", "-B", "/entry.py"]
    try:
        out = subprocess.run(cmd, cwd=ws, env=env, capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        raise SandboxError(f"The UAT run took longer than {timeout} seconds and was stopped.") from None
    finally:
        if server:
            server.shutdown()
            server.server_close()
        shutil.rmtree(ws / ".mock", ignore_errors=True)
    log = out.stdout + (f"\n{out.stderr}" if out.stderr else "")
    log_file.write_text(log)
    try:
        return json.loads(results.read_text()), log
    except (OSError, ValueError):
        raise SandboxError("The UAT runner stopped before finishing:\n" + log[-1500:]) from None


def _mac_profile(ws, port):
    q = json.dumps
    home = str(Path.home().resolve())
    # Later rules win. The home folder is unreadable except for this run's own files.
    return f"""(version 1)
(allow default)
(deny network*)
(allow network-outbound (remote ip "localhost:{port}"))
(deny file-write*)
(allow file-write* (subpath {q(str(ws))}))
(allow file-write-data (literal "/dev/null"))
(deny file-read-data (subpath {q(home)}))
(allow file-read-data (subpath {q(str(ws))}))
"""
