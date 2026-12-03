"""Probe the in-server login flow against the real passport service.

Starts the HTTP layer in-process, fetches the QR (saving the PNG), and polls the
status once. Costs one passport call, no chat request, so it never trips the
completion burst guard.

    python tools/serve_probe.py [--port 0]
"""

from __future__ import annotations

import base64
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


def main() -> int:
    httpd = server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    httpd.daemon_threads = True
    port = httpd.server_address[1]
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = "http://127.0.0.1:%d" % port
    print("server:", base)

    with urllib.request.urlopen(base + "/login", timeout=15) as r:
        html = r.read().decode("utf-8")
    print("/login      -> %d bytes html, has qr img: %s"
          % (len(html), "/login/qr" in html))

    with urllib.request.urlopen(base + "/login/qr", timeout=30) as r:
        png = r.read()
        ctype = r.headers.get("Content-Type")
    path = Path(__file__).resolve().parent.parent / "login_qr.png"
    path.write_bytes(png)
    dims = ""
    if png[:8] == b"\x89PNG\r\n\x1a\n" and len(png) > 24:
        w = int.from_bytes(png[16:20], "big")
        h = int.from_bytes(png[20:24], "big")
        dims = "%dx%d" % (w, h)
    print("/login/qr   -> %s %d bytes %s  saved: %s" % (ctype, len(png), dims, path.name))

    with urllib.request.urlopen(base + "/login/status", timeout=30) as r:
        status = json.loads(r.read())
    print("/login/status -> %s" % json.dumps(status, ensure_ascii=False))

    httpd.shutdown()
    httpd.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
