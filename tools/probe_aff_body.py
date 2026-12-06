"""Sweep the aff send_code body shape.

The aff route answers 4 参数错误 instead of 16 该应用无权限 — the route and app
identity are right, the body is incomplete. Common ByteDance passport bodies wrap
the payload (`params`, `data`, or a `base_infos` object) and often need
`aid`/`service`/`is6Digits`.

`mobile` is always a syntactically valid but unassigned number, so nothing is sent.

    python tools/probe_aff_body.py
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
SEND = "/passport/aff/web/mobile/send_code/"
MOBILE = "13800000000"

BODIES = {
    "flat": {"mobile": MOBILE, "type": 7},
    "flat + is6Digits": {"mobile": MOBILE, "type": 7, "is6Digits": 1},
    "flat + service": {"mobile": MOBILE, "type": 7, "service": "https://www.doubao.com"},
    "flat + next": {"mobile": MOBILE, "type": 7, "next": "https://www.doubao.com/chat/"},
    "wrapped params": {"params": {"mobile": MOBILE, "type": 7}},
    "wrapped data": {"data": {"mobile": MOBILE, "type": 7}},
    "phone key": {"phone": MOBILE, "type": 7},
    "mobile_number": {"mobile_number": MOBILE, "type": 7},
}


def main() -> int:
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
    print("csrf:", "ok" if token else "missing", "\n")

    for label, body in BODIES.items():
        url = BASE + SEND + ("?" + query if query else "")
        try:
            resp = requests.post(url, headers=headers, cookies=merged,
                                 data=json.dumps(body).encode(), timeout=40)
        except Exception as e:
            print("%-20s EXC %s" % (label, e))
            continue
        code = msg = ""
        try:
            d = resp.json()
            inner = d.get("data") or {}
            code = inner.get("error_code", "") or d.get("error_code", "")
            msg = inner.get("description", "") or d.get("message", "")
        except Exception:
            msg = (resp.text or "")[:40]
        print("%-20s code=%-6s %s" % (label, code, str(msg)[:38]))
        time.sleep(3)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
