"""Hit the path the desktop login actually uses.

Resolved from the module constants:
    i = "/passport/mobile"    -> oO.SEND_MOBILE_CODE = /passport/mobile/send_code/
    o = "/passport/aff/web"   -> P0.SEND_MOBILE_CODE = /passport/aff/web/mobile/send_code/
and the desktop dialog calls `passportApi.sendCode` -> P0 -> type 7.

So the endpoint is /passport/aff/web/mobile/send_code/ with type=7, not
/passport/send_activation_code/ (that is the x8 table, a different helper).

`mobile` is omitted so no SMS can be sent; error_code tells us if the route is right.

    python tools/probe_aff_login.py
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
    ("aff send type=7", "/passport/aff/web/mobile/send_code/", {"type": 7}),
    ("aff send type=34", "/passport/aff/web/mobile/send_code/", {"type": 34}),
    ("mobile send type=7", "/passport/mobile/send_code/", {"type": 7}),
    ("aff sms_login", "/passport/aff/web/mobile/sms_login/", {"type": 7}),
    ("aff check_code", "/passport/aff/web/mobile/check_code/", {"type": 7}),
]


def main() -> int:
    bheaders, bcookies, burl = browser_parts(CURL)
    sess = Session.load()
    merged = dict(sess.cookies)
    merged.update(bcookies)
    base_q = dict(p.split("=", 1) for p in burl.split("?", 1)[1].split("&") if "=" in p) \
        if "?" in burl else {}
    base_q.pop("real_aid", None)
    query = "&".join("%s=%s" % kv for kv in base_q.items())

    headers = dict(bheaders)
    headers["Content-Type"] = "application/json; encoding=utf-8"

    # csrf first
    r = requests.get(BASE + "/passport/safe/csrf_token?" + query,
                     headers=headers, cookies=merged, timeout=30)
    try:
        token = (r.json().get("data") or {}).get("passport_csrf_token") or ""
    except Exception:
        token = ""
    print("csrf:", "ok" if token else "missing")
    if token:
        headers["x-tt-passport-csrf-token"] = token
        merged["passport_csrf_token"] = token

    for label, path, body in CASES:
        url = BASE + path + ("?" + query if query else "")
        try:
            resp = requests.post(url, headers=headers, cookies=merged,
                                 data=json.dumps(body).encode(), timeout=40)
        except Exception as e:
            print("%-22s EXC %s" % (label, e))
            continue
        code = msg = ""
        try:
            d = resp.json()
            inner = d.get("data") or {}
            code = inner.get("error_code", "") or d.get("error_code", "")
            msg = inner.get("description", "") or d.get("message", "")
        except Exception:
            msg = (resp.text or "")[:40]
        print("%-22s http=%-3s code=%-7s %s" % (label, resp.status_code, code, str(msg)[:36]))
        time.sleep(3)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
