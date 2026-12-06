"""Try the client's own SMS-login parameters (type 7 / 34) on the real endpoints.

The bundle shows three separate flows with different `type` values:
    type 7  -> login send-code  + SMS_LOGIN
    type 34 -> not-logged-in send-code + CHECK_MOBILE_CODE
    type 1  -> verifyMobile
We had been sending 27, which belongs to none of them.

Every request here omits `mobile` so nothing can actually be delivered; the
server's error code tells us whether the route and parameters are accepted.

    python tools/probe_client_login.py
"""

from __future__ import annotations

import json
import sys
import time
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

import requests  # noqa: E402

from doubao_client.session import Session  # noqa: E402
from probe_bisect import CURL, browser_parts  # noqa: E402

BASE = "https://www.doubao.com"

# endpoint constants (o.oO / o.P0 tables) resolved to their web paths
ROUTES = {
    "SEND_MOBILE_CODE": "/passport/web/sms/send_code/",
    "CHECK_MOBILE_CODE": "/passport/web/sms/check_code/",
    "SMS_LOGIN": "/passport/web/sms/login/",
}

CASES = [
    ("send type=7", ROUTES["SEND_MOBILE_CODE"], {"type": 7}),
    ("send type=34", ROUTES["SEND_MOBILE_CODE"], {"type": 34}),
    ("check type=34", ROUTES["CHECK_MOBILE_CODE"], {"type": 34}),
    ("login type=7", ROUTES["SMS_LOGIN"], {"type": 7}),
]


def main() -> int:
    bheaders, bcookies, burl = browser_parts(CURL)
    sess = Session.load()
    merged = dict(sess.cookies)
    merged.update(bcookies)
    query = burl.split("?", 1)[1] if "?" in burl else ""
    headers = dict(bheaders)
    ct = headers.get("Content-Type") or ""
    headers["Content-Type"] = ct if "encoding=" in ct.lower() else \
        "application/json; encoding=utf-8"

    for label, path, body in CASES:
        url = BASE + path + ("?" + query if query else "")
        try:
            r = requests.post(url, headers=headers, cookies=merged,
                              data=json.dumps(body).encode(), timeout=40)
        except Exception as e:
            print("%-16s EXC %s" % (label, e))
            continue
        text = (r.text or "").replace("\n", " ")
        code = msg = ""
        try:
            d = r.json()
            data = d.get("data") if isinstance(d, dict) else {}
            code = (data or {}).get("error_code", "") or d.get("error_code", "")
            msg = (data or {}).get("description", "") or d.get("message", "")
        except Exception:
            pass
        print("%-16s http=%-3s code=%-6s %-24s %s"
              % (label, r.status_code, code, str(msg)[:24], text[:120]))
        time.sleep(3)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
