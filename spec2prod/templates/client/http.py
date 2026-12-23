"""HTTP transport: retries, timeouts and masked logging. Standard library only."""
import json
import logging
import os
import re
import time
import urllib.error
import urllib.request

log = logging.getLogger("integration")

SENSITIVE = re.compile(
    r"(secret|password|token|key|code$|member|agent|pan|mobile|phone|name|birth|dob|gst|aadhaar|account|consumer|email|address)",
    re.IGNORECASE,
)
NOT_SENSITIVE = {"errorCode"}


def mask(value):
    """Keep the last two characters so evidence stays traceable without exposing data."""
    text = str(value)
    return "*" * max(len(text) - 2, 4) + text[-2:] if len(text) > 4 else "****"


def masked(data):
    if isinstance(data, dict):
        return {
            k: mask(v) if SENSITIVE.search(k) and k not in NOT_SENSITIVE and not isinstance(v, (dict, list)) and v is not None
            else masked(v)
            for k, v in data.items()
        }
    if isinstance(data, list):
        return [masked(v) for v in data]
    return data


class Transport:
    def __init__(self, base_url, timeout=15, retries=2, evidence_path=None):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.retries = retries
        self.evidence_path = evidence_path
        self.case_id = None

    def send(self, method, path, headers, body, retry=True):
        """Return (http_status, response_dict). Retries network errors and 5xx only when `retry` is true."""
        payload = json.dumps(body).encode()
        attempts = self.retries + 1 if retry else 1
        for attempt in range(attempts):
            request = urllib.request.Request(
                self.base_url + path, data=payload, method=method,
                headers={"Content-Type": "application/json", **headers},
            )
            try:
                with urllib.request.urlopen(request, timeout=self.timeout) as response:
                    status, raw = response.status, response.read()
            except urllib.error.HTTPError as error:
                status, raw = error.code, error.read()
            except (urllib.error.URLError, TimeoutError):
                if attempt + 1 == attempts:
                    raise
                time.sleep(0.2 * 2 ** attempt)
                continue
            if status >= 500 and attempt + 1 < attempts:
                time.sleep(0.2 * 2 ** attempt)
                continue
            try:
                data = json.loads(raw or b"{}")
            except ValueError:
                data = {"raw": "response was not JSON"}
            self._record(method, path, headers, body, status, data)
            return status, data

    def _record(self, method, path, headers, body, status, data):
        entry = {
            "case": self.case_id, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "method": method, "path": path, "headers": masked(headers), "request": masked(body),
            "http_status": status, "response": masked(data),
        }
        log.info("%s %s -> %s", method, path, status)
        if self.evidence_path:
            with open(self.evidence_path, "a") as f:
                f.write(json.dumps(entry) + os.linesep)
