"""The passport API takes form-encoded bodies, not JSON.

Found in e06377_7118.js (the SDK's own request code):

    setRequestHeader("Content-Type", "application/x-www-form-urlencoded")
    setRequestHeader("Accept", "application/json")
    setRequestHeader("x-tt-passport-csrf-token", <csrf>)
    body = "server_data=1&need_session_dtrait=1"      // urlencoded

We have been posting JSON with a browser content-type. Sending the same payload as
a form is a different code path on the server, and would explain a generic
"手机号错误" for a number that works in the browser.

    python tools/probe_form.py --mobile 138xxxxxxxx
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path
from urllib.parse import urlencode

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

import requests  # noqa: E402

from doubao_client.countries import dial_code  # noqa: E402
from doubao_client.session import Session  # noqa: E402
from probe_bisect import CURL, browser_parts  # noqa: E402

BASE = "https://www.doubao.com"
SEND = "/passport/web/send_code/"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mobile", required=True)
    ap.add_argument("--country", default="CN")
    ap.add_argument("--type", type=int, default=7)
    args = ap.parse_args()

    local = "".join(ch for ch in args.mobile if ch.isdigit())
    dial = dial_code(args.country) or "86"
    # the UI's option value is `+${phone_code}`, so "+86" is what it holds
    variants = [
        ("bare", local),
        ("+dial space", "+%s %s" % (dial, local)),
        ("plus-dial joined", "+%s%s" % (dial, local)),
    ]

    bheaders, bcookies, burl = browser_parts(CURL)
    sess = Session.load()
    merged = dict(sess.cookies)
    merged.update(bcookies)
    q = dict(p.split("=", 1) for p in burl.split("?", 1)[1].split("&") if "=" in p) \
        if "?" in burl else {}
    q.pop("real_aid", None)
    qs = "&".join("%s=%s" % kv for kv in q.items())

    # csrf first, with the form-style headers the SDK uses
    base_headers = {
        "User-Agent": bheaders.get("User-Agent", ""),
        "Accept": "application/json",
        "Accept-Language": "zh-CN,zh;q=0.9",
        "Referer": BASE + "/chat/",
        "Origin": BASE,
    }
    r = requests.get(BASE + "/passport/safe/csrf_token?" + qs,
                     headers=base_headers, cookies=merged, timeout=30)
    try:
        token = (r.json().get("data") or {}).get("passport_csrf_token") or ""
    except Exception:
        token = ""
    print("csrf:", "ok" if token else "missing")
    if token:
        merged["passport_csrf_token"] = token

    headers = dict(base_headers)
    headers["Content-Type"] = "application/x-www-form-urlencoded"
    if token:
        headers["x-tt-passport-csrf-token"] = token

    for label, value in variants:
        form = {"mobile": value, "type": str(args.type),
                "server_data": "1", "need_session_dtrait": "1"}
        body = urlencode(form)
        try:
            resp = requests.post(BASE + SEND + "?" + qs, headers=headers,
                                 cookies=merged, data=body.encode(), timeout=40)
        except Exception as e:
            print("%-18s EXC %s" % (label, e))
            continue
        code = msg = ""
        try:
            d = resp.json()
            inner = d.get("data") or {}
            code = inner.get("error_code", "") or d.get("error_code", "")
            msg = inner.get("description", "") or d.get("message", "")
        except Exception:
            msg = (resp.text or "")[:40]
        print("%-18s %-16s code=%-7s %s"
              % (label, value[:16], code, str(msg)[:30]))
        if str(code) in ("0", "1105"):
            print("\n>>> accepted with form encoding: %r" % value)
            return 0
        if str(code) == "7":
            return 2
        time.sleep(6)
    print("\nno encoding accepted via form")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
