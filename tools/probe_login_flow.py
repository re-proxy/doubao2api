"""Exercise the new /login endpoints in-process (no SMS is sent).

Uses an impossible 11-digit number (no valid mobile prefix) so that even if the
captcha gate did not trigger, nothing could be delivered to a real phone.

    python tools/probe_login_flow.py
"""

from __future__ import annotations

import json
import sys
import threading
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

from doubao_client import server  # noqa: E402

FAKE_MOBILE = "10000000000"


def post(port: int, path: str, payload: dict) -> dict:
    req = urllib.request.Request(
        "http://127.0.0.1:%d%s" % (port, path),
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read())


def main() -> int:
    httpd = server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    httpd.daemon_threads = True
    port = httpd.server_address[1]
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    print("server on 127.0.0.1:%d" % port)

    with urllib.request.urlopen("http://127.0.0.1:%d/login" % port, timeout=10) as r:
        html = r.read().decode("utf-8")
    print("/login -> %d bytes, has captcha cdn: %s, has /login/start: %s"
          % (len(html), "secsdk-captcha" in html, "/login/start" in html))

    t0 = time.time()
    res = post(port, "/login/start", {"mobile": FAKE_MOBILE})
    print("\nPOST /login/start -> %s  (%.1fs)" % (json.dumps(res, ensure_ascii=False)[:400], time.time() - t0))
    attempt = res.get("attempt") or {}
    conf = attempt.get("verify_conf") or ""
    print("stage          :", res.get("stage"))
    print("verify_conf len:", len(conf))
    if conf:
        try:
            d = json.loads(conf)
            print("decision keys  :", sorted(d)[:12])
            print("subtype        :", d.get("subtype"), "| scene:", d.get("verify_scene"))
            print("verify_event   :", d.get("verify_event"))
        except Exception as e:
            print("conf not json:", e)

    httpd.shutdown()
    httpd.server_close()
    return 0 if res.get("stage") == "captcha" else 1


if __name__ == "__main__":
    raise SystemExit(main())
