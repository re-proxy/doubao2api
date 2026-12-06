"""Test the client's real SMS endpoints, with paths read from the bundle.

Table (e00092_94.js):
    MOBILE_CODE_URL          /send_activation_code/      (send a login code)
    MOBILE_CODE_URL_V2       /send_activation_code/v2/
    MOBILE_CODE_LOGIN_URL    /quick_login/               (code -> session)
    MOBILE_CODE_LOGIN_URL_V2 /quick_login/v2/
    CHECK_LOGIN              /check_login/

`mobile` is omitted on purpose so no SMS can be delivered; the returned
error_code is what tells us whether the route+params are right.

    python tools/probe_real_login.py
"""

from __future__ import annotations

import json
import sys
import time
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

CASES = [
    # The table stores suffixes; the SDK prefixes them with /passport.
    ("send type=7", "/passport/send_activation_code/", {"type": 7}),
    ("send v2 type=7", "/passport/send_activation_code/v2/", {"type": 7}),
    ("send type=34", "/passport/send_activation_code/", {"type": 34}),
    ("quick_login type=7", "/passport/quick_login/", {"type": 7}),
    ("check_login", "/passport/check_login/", {}),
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
            print("%-34s EXC %s" % (label, e))
            continue
        text = (r.text or "").replace("\n", " ")
        code = msg = ""
        try:
            d = r.json()
            inner = d.get("data") if isinstance(d, dict) else {}
            code = (inner or {}).get("error_code", "") or d.get("error_code", "")
            msg = (inner or {}).get("description", "") or d.get("message", "")
        except Exception:
            pass
        print("%-34s http=%-3s code=%-7s %-20s %s"
              % (label, r.status_code, code, str(msg)[:20], text[:110]))
        time.sleep(3)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
