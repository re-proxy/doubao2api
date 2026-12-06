"""Does 1003 mean "bad format" or "this number has no account"?

This matters: if 1003 is an existence check, no encoding will ever succeed for an
unregistered number, and the user's real number should work with the plain form we
already send.

Evidence available without an account:
  * a definitely-nonexistent number must return 1003 for EVERY encoding, including
    ones that are syntactically identical to a real login;
  * an over-long or under-long string should produce a *different* code (pure
    format validation), if format is checked separately.

So compare a well-formed-but-unassigned number against deliberately malformed ones
on the same route. If malformed numbers give 1003 too, format and existence cannot
be told apart and the caller simply must supply a registered number.

    python tools/probe_code_semantics.py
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
SEND = "/passport/web/send_code/"

CASES = [
    ("well-formed unassigned", "13800000000"),
    ("too short", "1380000"),
    ("too long", "1380000000012345"),
    ("letters mixed", "138abc00000"),
    ("all zeros", "00000000000"),
    ("landline-like", "01088888888"),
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

    for label, value in CASES:
        try:
            resp = requests.post(BASE + SEND + "?" + qs, headers=headers,
                                 cookies=merged,
                                 data=json.dumps({"mobile": value, "type": 7}).encode(),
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
            msg = (resp.text or "")[:30]
        print("%-24s %-18s code=%-7s %s"
              % (label, value[:18], code, str(msg)[:30]))
        if str(code) == "7":
            print("\nrate limited; stop here and retry later")
            return 2
        time.sleep(7)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
