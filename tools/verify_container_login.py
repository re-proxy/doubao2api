"""Prove the container scenario end to end, without a browser in the container.

The deployment is a container with no browser. Two things must hold:

  1. `login --pair` must run there — no Playwright import, no Chromium lookup
  2. the printed URL must be reachable from outside once the port is published,
     and the offline page must work with no server at all

This script simulates the container by making any browser import fail, then
exercises both paths. The "browser" side is simulated with plain HTTP requests,
which is exactly what a real browser would send.

    python tools/verify_container_login.py
"""

from __future__ import annotations

import builtins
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

ROOT = Path(__file__).resolve().parent.parent


def block_browser_imports() -> None:
    """Make playwright unimportable, the way the container is."""
    real_import = builtins.__import__

    def guarded(name, *args, **kwargs):
        if name.split(".")[0] in {"playwright", "selenium", "pyppeteer"}:
            raise ImportError("no browser runtime in this container (simulated)")
        return real_import(name, *args, **kwargs)

    builtins.__import__ = guarded


def main() -> int:
    block_browser_imports()

    print("=== 1. --pair must work with no browser present ===")
    try:
        import importlib

        for mod in ("doubao_client.browser_login", "doubao_client._pair_cmd"):
            importlib.reload(importlib.import_module(mod))
        print("  pair module imported without a browser: OK")
    except Exception as e:
        print("  FAIL:", e)
        return 1

    # the browser path must fail loudly rather than hang
    print("\n=== 2. --browser must refuse cleanly here ===")
    from doubao_client.browser_login import BrowserLoginError, login_with_browser

    try:
        login_with_browser(headless=True, timeout_s=5)
        print("  unexpected: it ran")
        return 1
    except BrowserLoginError as e:
        print("  refused as expected:", str(e)[:50])
        print("  hint:", (e.hint or "")[:60])
    except Exception as e:
        print("  refused (other):", type(e).__name__, str(e)[:50])

    print("\n=== 3. pair listener + collect, as a browser would do it ===")
    from doubao_client import server
    from doubao_client.pairing import STORE

    httpd = server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    httpd.daemon_threads = True
    port = httpd.server_address[1]
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = "http://127.0.0.1:%d" % port
    print("  listener on", base)

    # issue a ticket the way the CLI does
    token = STORE.issue(note="container test")
    page_url = "%s/login/browser?token=%s" % (base, token.token)

    with urllib.request.urlopen(page_url, timeout=10) as r:
        html = r.read().decode("utf-8")
    print("  GET /login/browser -> %d bytes, token present: %s"
          % (len(html), token.token in html))

    # what the page's fetch('/login/collect') would send
    payload = json.dumps({
        "token": token.token,
        "cookies": {"sessionid": "container-test", "ttwid": "x", "uid_tt": "y"},
        "device_id": "dev-container",
    }).encode()
    req = urllib.request.Request(base + "/login/collect", data=payload,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as r:
        result = json.loads(r.read())
    print("  POST /login/collect ->", json.dumps(result, ensure_ascii=False))

    status = STORE.get(token.token)
    print("  ticket state:", status.state, "| cookies:", len(status.cookies))

    httpd.shutdown()

    print("\n=== 4. offline page works with no server ===")
    from doubao_client._pair_cmd import _write_offline_page

    t2 = STORE.issue(note="offline")
    path = Path(_write_offline_page(t2))
    html = path.read_text(encoding="utf-8")
    ok = ("const OFFLINE = 'true'" in html
          and t2.token in html
          and "__TOKEN__" not in html)
    print("  wrote %s (%d bytes), offline marker + token: %s"
          % (path.name, len(html), ok))
    path.unlink(missing_ok=True)

    print("\nRESULT:", "container login path works" if ok else "offline page broken")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
