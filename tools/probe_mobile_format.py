"""Why does a real number still get 1003 手机号错误?

Two possibilities:
  a) the number never reaches the body (our form/JSON drops it), or
  b) the phone must carry a country prefix (`+86` / `86`) as the client sends it.

The passport UI has a country-code selector and passes `mobile` as
"<region> <number>" in some paths (`e.split(" ")?.[0]` in the error context), so
a bare 11-digit string may be incomplete.

This runs the real send_code with several encodings and prints the verdict for
each. No SMS is expected to be delivered for the fake ones.

    python tools/probe_mobile_format.py --mobile 138xxxxxxxx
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
SEND = "/passport/web/send_code/"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mobile", required=True, help="real phone number, digits only")
    args = ap.parse_args()
    num = "".join(ch for ch in args.mobile if ch.isdigit())
    print("input digits:", num, "len:", len(num))

    # variants of how the number could be encoded on the wire
    variants = {
        "bare": {"mobile": num, "type": 7},
        "+86 prefix": {"mobile": "+86" + num, "type": 7},
        "86 prefix": {"mobile": "86" + num, "type": 7},
        "region + space": {"mobile": "+86 " + num, "type": 7},
        "mobile_area": {"mobile": num, "area_code": "86", "type": 7},
        "mobile_type34": {"mobile": num, "type": 34},
    }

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

    for label, body in variants.items():
        shown = {k: v for k, v in body.items() if k != "mobile"}
        shown["mobile"] = str(body["mobile"])[:3] + "***" + str(body["mobile"])[-2:]
        try:
            resp = requests.post(BASE + SEND + "?" + qs, headers=headers,
                                 cookies=merged, data=json.dumps(body).encode(),
                                 timeout=40)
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
            msg = (resp.text or "")[:40]
        print("%-16s %-34s code=%-7s %s"
              % (label, json.dumps(shown, ensure_ascii=False), code, str(msg)[:28]))
        time.sleep(4)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
