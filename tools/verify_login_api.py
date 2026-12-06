"""End-to-end check of the login API (no real SMS is sent).

Starts the HTTP layer in-process and exercises the three endpoints the way a
browser or curl would. A deliberately invalid number is used so nothing can be
delivered; the point is to prove the API is wired and says something actionable.

    python tools/verify_login_api.py
"""

from __future__ import annotations

import json
import sys
import threading
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

from doubao_client import server  # noqa: E402


def post(port: int, path: str, body: dict, timeout: float = 60.0) -> dict:
    req = urllib.request.Request(
        "http://127.0.0.1:%d%s" % (port, path),
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        return {"_http": e.code, "_body": e.read().decode("utf-8", "replace")[:200]}


def main() -> int:
    httpd = server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    httpd.daemon_threads = True
    port = httpd.server_address[1]
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = "http://127.0.0.1:%d" % port
    print("server on", base)

    # 1. the page is served and is the SMS form
    with urllib.request.urlopen(base + "/login", timeout=10) as r:
        html = r.read().decode("utf-8")
    print("/login: %d bytes | sms form: %s | new-user button: %s"
          % (len(html), '/login/start' in html, 'bNew' in html))

    # 2. bad number is rejected locally, before any network call
    r = post(port, "/login/start", {"mobile": "123"})
    print("/login/start (bad number):", json.dumps(r, ensure_ascii=False)[:200])

    # 3. a well-formed but unassigned number reaches upstream and comes back
    #    with a business-level verdict
    r = post(port, "/login/start", {"mobile": "13800000000"})
    print("/login/start (fake number):", json.dumps(r, ensure_ascii=False)[:300])

    # 4. a code without a pending login fails cleanly
    r = post(port, "/login/code", {"mobile": "13800000000", "code": "123456"})
    print("/login/code:", json.dumps(r, ensure_ascii=False)[:300])

    # 5. health still works
    with urllib.request.urlopen(base + "/health", timeout=10) as r:
        print("/health:", json.loads(r.read()))

    httpd.shutdown()
    httpd.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
