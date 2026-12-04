"""Plumbing probe for `login --browser`: launch, connect over CDP, read cookies.

Does not require you to log in; it just proves the browser, the debugging port
and the cookie harvest all work, then closes the browser.

    python tools/probe_browser.py [--keep-open]
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

from doubao_client.browser_login import BrowserLogin, find_browser  # noqa: E402
from doubao_client.session import Session  # noqa: E402


def main() -> int:
    keep = "--keep-open" in sys.argv
    print("browser:", find_browser(None))
    flow = BrowserLogin(session=Session())
    try:
        flow.start()
        print("debug port:", flow.port)
        jar = flow.cookies()
        print("cookies for doubao.com: %d" % len(jar))
        for name in sorted(jar):
            print("  %-24s %d chars" % (name, len(jar[name])))
        print("logged in:", flow.has_login(jar))
        print("OK: CDP cookie harvest works" if jar else "NOTE: no doubao cookies yet (expected before login)")
    finally:
        flow.stop(close_browser=not keep)
        print("browser closed" if not keep else "browser left open")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
