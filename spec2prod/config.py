"""Settings read from the environment."""
import os
import sys
from pathlib import Path

CLOUD = os.environ.get("SPEC2PROD_MODE") == "cloud"


def _data_dir():
    if os.environ.get("SPEC2PROD_DATA"):
        return Path(os.environ["SPEC2PROD_DATA"])
    if sys.platform == "darwin":
        return Path.home() / "Library/Application Support/Spec2Prod"
    if sys.platform == "win32":
        return Path(os.environ.get("LOCALAPPDATA", Path.home())) / "Spec2Prod"
    return Path.home() / ".local/share/spec2prod"


DATA = _data_dir()
PORT = int(os.environ.get("PORT") or os.environ.get("SPEC2PROD_PORT") or 8321)
PUBLIC_URL = os.environ.get("SPEC2PROD_PUBLIC_URL", f"http://localhost:{PORT}").rstrip("/")
MAX_PDF = 20 * 1024 * 1024
GITHUB_APP = os.environ.get("GITHUB_APP_SLUG", "")  # the name in github.com/apps/NAME
RUNS_PER_DAY = int(os.environ.get("SPEC2PROD_RUNS_PER_DAY", 10))  # cloud only


def oauth(provider):
    """(client_id, client_secret) for a sign-in provider, or None when it is not set up."""
    pair = os.environ.get(f"{provider.upper()}_CLIENT_ID"), os.environ.get(f"{provider.upper()}_CLIENT_SECRET")
    return pair if all(pair) else None
