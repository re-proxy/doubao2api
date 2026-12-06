"""Brute-force the exact `mobile` encoding the passport route accepts.

The country selector's option value is `+${phone_code}` (i.e. "+86"), and the
error context splits on a space, so the wire value is plausibly "+86 138…" or
"+86138…". We have only ever sent bare digits or "<dial> <local>" without the
plus.

This sends one request per candidate, spaced out, and prints each verdict.
Run with a REAL number: 1003 means "not a phone", so a format that returns 0 or
1105 is the winner and you will get an SMS.

    python tools/probe_mobile_exact.py --mobile 138xxxxxxxx
    python tools/probe_mobile_exact.py --mobile 138xxxxxxxx --country HK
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

from doubao_client.countries import dial_code  # noqa: E402
from doubao_client.session import Session  # noqa: E402
from probe_bisect import CURL, browser_parts  # noqa: E402

BASE = "https://www.doubao.com"
SEND = "/passport/web/send_code/"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mobile", required=True, help="local number, digits only")
    ap.add_argument("--country", default="CN", help="ISO country code (default CN)")
    ap.add_argument("--type", type=int, default=7)
    args = ap.parse_args()

    local = "".join(ch for ch in args.mobile if ch.isdigit())
    dial = dial_code(args.country) or "86"
    print("country=%s dial=%s local=%s" % (args.country, dial, local))

    candidates = []
    seen = set()

    def add(label, value):
        if value in seen:
            return
        seen.add(value)
        candidates.append((label, value))

    add("bare", local)
    add("+dial space", "+%s %s" % (dial, local))
    add("+dial joined", "+%s%s" % (dial, local))
    add("dial space", "%s %s" % (dial, local))
    add("dial joined", "%s%s" % (dial, local))
    add("(dial) local", "(%s)%s" % (dial, local))
    add("+dial-local", "+%s-%s" % (dial, local))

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

    for label, value in candidates:
        body = {"mobile": value, "type": args.type}
        masked = value[:4] + "***" + value[-2:]
        try:
            resp = requests.post(BASE + SEND + "?" + qs, headers=headers,
                                 cookies=merged, data=json.dumps(body).encode(),
                                 timeout=40)
        except Exception as e:
            print("%-14s %-12s EXC %s" % (label, masked, e))
            continue
        code = msg = ""
        try:
            d = resp.json()
            inner = d.get("data") or {}
            code = inner.get("error_code", "") or d.get("error_code", "")
            msg = inner.get("description", "") or d.get("message", "")
        except Exception:
            msg = (resp.text or "")[:30]
        win = str(code) in ("0", "1105")     # sent, or captcha asked for
        rate = str(code) == "7"
        print("%-14s %-12s code=%-7s %s %s"
              % (label, masked, code, str(msg)[:26],
                 "<== ACCEPTED" if win else ("(rate limited)" if rate else "")))
        if win:
            print("\n>>> the accepted encoding is %r" % value)
            return 0
        if rate:
            print("\nhit the rate limit; rerun in a couple of minutes to continue")
            return 2
        time.sleep(6)          # do not trip 7 访问太频繁
    print("\nall encodings rejected")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
