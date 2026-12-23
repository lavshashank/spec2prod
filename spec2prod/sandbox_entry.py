"""Linux sandbox entry point: starts the mock on the sandbox's own loopback, then runs the UAT cases against it."""
import os
import subprocess
import sys
import time

port_file = "/tmp/port"
mock = subprocess.Popen([sys.executable, "/mock_provider.py", "/work/.mock/truth.json", port_file])
for _ in range(100):
    if os.path.exists(port_file) and os.path.getsize(port_file):
        break
    time.sleep(0.05)
with open(port_file) as f:
    base = "http://127.0.0.1:" + f.read()
env = {**os.environ, "UAT_BASE_URL": base, "UAT_CONTROL_URL": base + "/__control"}
code = subprocess.call([sys.executable, "-B", "-I", "uat/run_uat.py"], env=env)
mock.kill()
sys.exit(code)
