"""The real send-code path is /passport/web/send_code/.

Dumped straight out of the passport module's own table (module sR, table `s`):

    n = "/passport/web"
    SEND_MOBILE_CODE  : `${n}/send_code/`          -> /passport/web/send_code/
    SMS_LOGIN         : `${n}/sms_login/`          -> /passport/web/sms_login/
    CHECK_MOBILE_CODE : `${n}/mobile/check_code/`
    VERIFY_MOBILE_CODE: `${n}/validate_code/`
    SMS_LOGIN_CONTINUE: `${n}/sms_login_continue/`
    CHECK_LOGIN       : "/passport/account/info/v2/"

Earlier I tried /passport/web/sms/send_code/ (one extra segment) and the aff
variant; this is the actual one.

`mobile` is a syntactically valid but unassigned number, so nothing is delivered;
error code 1105 (captcha) or 0 both mean the route+params are accepted.

    python tools/probe_web_send.py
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
MOBILE = "13800000000"

CASES = [
    ("send_code type=7", "/passport/web/send_code/", {"mobile": MOBILE, "type": 7}),
    ("send_code + is6Digits", "/passport/web/send_code/",
     {"mobile": MOBILE, "type": 7, "is6Digits": 1}),
    ("send_code type=34", "/passport/web/send_code/", {"mobile": MOBILE, "type": 34}),
    ("validate_code", "/passport/web/validate_code/", {"mobile": MOBILE, "type": 7}),
    ("mobile/check_code", "/passport/web/mobile/check_code/", {"mobile": MOBILE}),
    ("sms_login", "/passport/web/sms_login/", {"mobile": MOBILE, "code": "000000", "type": 7}),
]


def main() -> int:
    bheaders, bcookies, burl = browser_parts(CURL)
    sess = Session.load()
    merged = dict(sess.cookies)
    merged.update(bcookies)
    q = dict(p.split("=", 1) for p in burl.split("?", 1)[1].split("&") if "=" in p) \
        if "?" in burl else {}
    q.pop("real_aid", None)
    qs = "&".join("%s=%s" % kv for kv in q.items())
    headers = dict(bheaders)
    headers["Content-Type"] = "application/json; encoding=utf-8"

    r = requests.get(BASE + "/passport/safe/csrf_token?" + qs,
                     headers=headers, cookies=merged, timeout=30)
    try:
        token = (r.json().get("data") or {}).get("passport_csrf_token") or ""
    except Exception:
        token = ""
    if token:
        headers["x-tt-passport-csrf-token"] = token
        merged["passport_csrf_token"] = token
    print("csrf:", "ok" if token else "missing", "\n")

    for label, path, body in CASES:
        try:
            resp = requests.post(BASE + path + "?" + qs, headers=headers,
                                 cookies=merged, data=json.dumps(body).encode(),
                                 timeout=40)
        except Exception as e:
            print("%-24s EXC %s" % (label, e))
            continue
        code = msg = ""
        try:
            d = resp.json()
            inner = d.get("data") or {}
            code = inner.get("error_code", "") or d.get("error_code", "")
            msg = inner.get("description", "") or d.get("message", "")
        except Exception:
            msg = (resp.text or "")[:40]
        print("%-24s code=%-7s %s" % (label, code, str(msg)[:34]))
        time.sleep(3)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
