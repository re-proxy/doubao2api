"""Send the SDK identification params the passport transport always adds.

Found in the transport's `yz` middleware (e06617_7358.js):

    params = {
        passport_jssdk_version: "5.1.3",
        passport_jssdk_type: "lite",
        is_from_ttaccountsdk: 1,
        aid, language, account_app_language,
        ...callerParams, ...generalParams
    }

Until now we sent none of these. The server answers 3052 (a missing-field code)
on the form path, which fits: it does not recognise the request as coming from the
passport jssdk at all.

    python tools/probe_sdk_params.py --mobile 138xxxxxxxx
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


def sdk_params() -> dict[str, str]:
    """The identification block the jssdk attaches to every call."""
    return {
        "passport_jssdk_version": "5.1.3",
        "passport_jssdk_type": "lite",
        "is_from_ttaccountsdk": "1",
        "language": "zh",
        "account_app_language": "zh-CN",
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mobile", required=True)
    ap.add_argument("--country", default="CN")
    ap.add_argument("--type", type=int, default=7)
    ap.add_argument("--json", action="store_true", help="use a JSON body instead of a form")
    args = ap.parse_args()

    local = "".join(ch for ch in args.mobile if ch.isdigit())
    dial = dial_code(args.country) or "86"
    candidate = local if dial == "86" else "%s %s" % (dial, local)

    bheaders, bcookies, burl = browser_parts(CURL)
    sess = Session.load()
    merged = dict(sess.cookies)
    merged.update(bcookies)
    q = dict(p.split("=", 1) for p in burl.split("?", 1)[1].split("&") if "=" in p) \
        if "?" in burl else {}
    q.pop("real_aid", None)

    # the jssdk adds its params to the QUERY string
    q.update(sdk_params())
    q["aid"] = "497858"

    headers = {
        "User-Agent": bheaders.get("User-Agent", ""),
        "Accept": "application/json, text/javascript",
        "Accept-Language": "zh-CN,zh;q=0.9",
        "Referer": BASE + "/chat/",
        "Origin": BASE,
    }
    qs = "&".join("%s=%s" % kv for kv in q.items())

    # csrf (also with the sdk params, as the transport would)
    r = requests.get(BASE + "/passport/safe/csrf_token?" + qs,
                     headers=headers, cookies=merged, timeout=30)
    try:
        token = (r.json().get("data") or {}).get("passport_csrf_token") or ""
    except Exception:
        token = ""
    print("csrf:", "ok" if token else "missing")
    if token:
        merged["passport_csrf_token"] = token

    if args.json:
        headers["Content-Type"] = "application/json; encoding=utf-8"
        body = {"mobile": candidate, "type": args.type}
        data = __import__("json").dumps(body).encode()
    else:
        headers["Content-Type"] = "application/x-www-form-urlencoded"
        body = {"mobile": candidate, "type": str(args.type)}
        data = urlencode(body).encode()
    if token:
        headers["x-tt-passport-csrf-token"] = token

    url = BASE + SEND + "?" + qs
    print("POST", SEND)
    print("body:", body)
    print("sdk params added:", len(sdk_params()))
    try:
        resp = requests.post(url, headers=headers, cookies=merged, data=data, timeout=40)
    except Exception as e:
        print("EXC", e)
        return 1

    code = msg = extra = ""
    try:
        d = resp.json()
        inner = d.get("data") or {}
        code = inner.get("error_code", "") or d.get("error_code", "")
        msg = inner.get("description", "") or d.get("message", "")
        extra = (inner.get("verify_center_decision_conf") or "") and "captcha present"
    except Exception:
        msg = (resp.text or "")[:80]
    print("\ncode=%-7s %s %s" % (code, str(msg)[:40], extra))
    if str(code) in ("0", "1105"):
        print(">>> ACCEPTED")
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
