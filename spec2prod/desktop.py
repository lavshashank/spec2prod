"""The Mac and Windows app: the same server in the background, shown in its own window."""
import socket
import sys
import threading
import time
import traceback

from . import config


def main():
    import uvicorn
    import webview

    config.DATA.mkdir(parents=True, exist_ok=True)
    if sys.stdout is None:  # a windowed app has no console to write to
        sys.stdout = sys.stderr = open(config.DATA / "app.log", "a", buffering=1)
    sock = socket.socket()
    try:
        sock.bind(("127.0.0.1", config.PORT))
    except OSError:
        sock.bind(("127.0.0.1", 0))  # another copy or program uses the usual port
    from .app import app
    server = uvicorn.Server(uvicorn.Config(app, log_level="warning"))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()
    while not server.started and thread.is_alive():
        time.sleep(0.05)
    webview.settings["ALLOW_DOWNLOADS"] = True
    webview.create_window("Spec2Prod", f"http://localhost:{sock.getsockname()[1]}/app/", width=1360, height=900, min_size=(420, 600), background_color="#0b0b0c")
    webview.start(private_mode=False, storage_path=str(config.DATA / "window"))
    server.should_exit = True
    thread.join(5)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        config.DATA.mkdir(parents=True, exist_ok=True)
        (config.DATA / "crash.log").write_text(traceback.format_exc())
        raise
