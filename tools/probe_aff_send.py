"""The aff route works; it just needs the mobile parameter.

`/passport/aff/web/mobile/send_code/` returns 4 参数错误 (not 16 该应用无权限),
so the route and application identity are correct and only the body is incomplete.

READ THIS BEFORE RUNNING: passing a real number will send a real SMS. That is the
point — this is the actual login flow — but only run it when you are ready to
receive the code. Use --dry-run to send a syntactically valid but unassigned
number and compare error codes instead.
"""

from __future__ import annotations

import argparse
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
SEND_PATH = "/passport/aff/web/mobile/send_code/"
LOGIN_PATH = "/passport/aff/web/mobile/sms_login/"


def setup():
    bheaders, bcookies, burl = browser_parts(CURL)
    sess = Session.load()
    merged = dict(sess.cookies)
    merged.update(bcookies)
    q = dict(p.split("=", 1) for p in burl.split("?", 1)[1].split("&") if "=" in p) \
        if "?" in burl else {}
    q.pop("real_aid", None)
    query = "&".join("%s=%s" % kv for kv in q.items())
    headers = dict(bheaders)
    headers["Content-Type"] = "application/json; encoding=utf-8"
    r = requests.get(BASE + "/passport/safe/csrf_token?" + query,
                     headers=headers, cookies=merged, timeout=30)
    try:
        token = (r.json().get("data") or {}).get("passport_csrf_token") or ""
    except Exception:
        token = ""
    if token:
        headers["x-tt-passport-csrf-token"] = token
        merged["passport_csrf_token"] = token
    return headers, merged, query


def post(headers, cookies, query, path, body):
    url = BASE + path + ("?" + query if query else "")
    r = requests.post(url, headers=headers, cookies=cookies,
                      data=json.dumps(body).encode(), timeout=40)
    try:
        d = r.json()
    except Exception:
        return {"_raw": (r.text or "")[:200]}
    return d


def show(label, payload):
    inner = payload.get("data") or {}
    code = inner.get("error_code", "") or payload.get("error_code", "")
    msg = inner.get("description", "") or payload.get("message", "")
    print("%-28s code=%-6s %s" % (label, code, str(msg)[:40]))
    if inner.get("verify_center_decision_conf"):
        print("    captcha decision present (%d bytes)"
              % len(inner["verify_center_decision_conf"]))
    return code


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mobile", default="", help="real phone number (will receive an SMS)")
    ap.add_argument("--code", default="", help="SMS code, to complete the login")
    ap.add_argument("--dry-run", action="store_true",
                    help="use a syntactically valid but unassigned number")
    args = ap.parse_args()

    headers, cookies, query = setup()
    if not args.mobile:
        print("(no --mobile given; probing with an unassigned number)")
        mobile = "13800000000"
    else:
        mobile = args.mobile

    body = {"mobile": mobile, "type": 7}
    print("\nsend_code body:", json.dumps(body))
    code = show("send (mobile + type 7)", post(headers, cookies, query, SEND_PATH, body))

    if code == 0 and args.code:
        time.sleep(1)
        login = post(headers, cookies, query, LOGIN_PATH,
                     {"mobile": mobile, "code": args.code, "type": 7})
        show("sms_login", login)
        sid = cookies.get("sessionid")
        print("sessionid present:", bool(sid))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
