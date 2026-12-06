"""The passport routes need the CSRF header, not just an aid.

16 该应用无权限 came back for every aid, which means the aid is not the gate —
the request is not recognised as a passport SDK call at all. The client's own
request interceptor adds `x-tt-passport-csrf-token` from the cookie, and passport
also wants the request to look like it came from its SDK.

Get a fresh csrf token, then retry with the header present.

    python tools/probe_csrf.py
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


def main() -> int:
    bheaders, bcookies, burl = browser_parts(CURL)
    sess = Session.load()
    merged = dict(sess.cookies)
    merged.update(bcookies)
    base_q = dict(p.split("=", 1) for p in burl.split("?", 1)[1].split("&") if "=" in p) \
        if "?" in burl else {}
    query = "&".join("%s=%s" % kv for kv in base_q.items())

    headers = dict(bheaders)
    headers["Content-Type"] = "application/json; encoding=utf-8"

    # 1. fetch a csrf token
    q = dict(base_q)
    q.pop("real_aid", None)
    r = requests.get(BASE + "/passport/safe/csrf_token/?" +
                     "&".join("%s=%s" % kv for kv in q.items()),
                     headers=headers, cookies=merged, timeout=30)
    try:
        token = (r.json().get("data") or {}).get("passport_csrf_token") or ""
    except Exception:
        token = ""
    print("csrf:", "present" if token else "MISSING", "| http:", r.status_code)
    if not token:
        print("body:", (r.text or "")[:200])

    # 2. retry send-code with the header
    h = dict(headers)
    if token:
        h["x-tt-passport-csrf-token"] = token
        merged["passport_csrf_token"] = token
    for label, path, body in (
        ("with csrf", "/passport/send_activation_code/", {"type": 7}),
        ("csrf + verify", "/passport/web/get_qrcode/", {}),
    ):
        url = BASE + path + ("?" + query if query else "")
        s = requests.Session()
        try:
            resp = s.post(url, headers=h, cookies=merged,
                          data=json.dumps(body).encode(), timeout=40)
        except Exception as e:
            print("%-16s EXC %s" % (label, e))
            continue
        code = msg = ""
        try:
            d = resp.json()
            inner = d.get("data") or {}
            code = inner.get("error_code", "") or d.get("error_code", "")
            msg = inner.get("description", "") or d.get("message", "")
        except Exception:
            msg = (resp.text or "")[:50]
        print("%-16s http=%-3s code=%-7s %s" % (label, resp.status_code, code, str(msg)[:36]))
        time.sleep(3)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
