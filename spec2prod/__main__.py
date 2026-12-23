"""Start Spec2Prod.

  spec2prod                 run the server and open the dashboard
  spec2prod serve           run the server only
  spec2prod samples DIR     write the two sample specs as PDFs
  spec2prod admin-login EMAIL   set the email and password for the cloud admin portal
"""
import sys
import threading
import webbrowser
from pathlib import Path


def main():
    from . import config
    args = sys.argv[1:]
    if args[:1] == ["samples"]:
        from . import specgen
        out = Path(args[1] if len(args) > 1 else ".")
        out.mkdir(parents=True, exist_ok=True)
        for name, make in specgen.SAMPLES.items():
            (out / f"{name}.pdf").write_bytes(make())
            print(out / f"{name}.pdf")
        return
    if args[:1] == ["admin-login"] and len(args) == 2:
        from getpass import getpass
        from . import admin
        from .pdf import SpecError
        if not sys.stdin.isatty():
            sys.exit("Run this in a terminal, so the password stays hidden while you type it.")
        password = getpass("New admin password, at least 12 characters (hidden): ")
        if password != getpass("Type it again: "):
            sys.exit("Those did not match. Nothing was changed.")
        try:
            admin.set_login(args[1], password)
        except SpecError as e:
            sys.exit(f"{e} Nothing was changed.")
        print("Saved. Log in at /admin/ with this email and password.")
        return
    if args not in ([], ["serve"]):
        sys.exit(__doc__)
    if config.CLOUD:
        import os
        missing = [k for k in ("SPEC2PROD_PUBLIC_URL", "SPEC2PROD_SECRET_KEY", "GITHUB_CLIENT_ID", "GITHUB_CLIENT_SECRET") if not os.environ.get(k)]
        if missing:
            sys.exit("Cloud mode needs these environment variables: " + ", ".join(missing))
    import uvicorn
    if not args and not config.CLOUD:
        threading.Timer(1.5, webbrowser.open, [f"http://localhost:{config.PORT}/app/"]).start()
    uvicorn.run("spec2prod.app:app", host="0.0.0.0" if config.CLOUD else "127.0.0.1", port=config.PORT, proxy_headers=config.CLOUD)


if __name__ == "__main__":
    main()
