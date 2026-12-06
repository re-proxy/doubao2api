"""The login class uses x8.MOBILE_CODE_URL, not P0.SEND_MOBILE_CODE.

Module J0h is the login service (the one behind the phone+SMS dialog). Its
baseSendMobileCode is:

    url  : n.x8.MOBILE_CODE_URL          -> "/send_activation_code/"
    data : MF({mobile, type, ...}, ["mobile","type"])

Meanwhile the earlier `sendCode` I found on another service used
`P0.SEND_MOBILE_CODE`. Three different services, three different routes:

    P0.SEND_MOBILE_CODE    /passport/aff/web/mobile/send_code/    (affiliate)
    oO.SEND_MOBILE_CODE    /passport/mobile/send_code/            (in-app)
    x8.MOBILE_CODE_URL     /send_activation_code/                 (web login)  <-- ours

So the correct endpoint for the web login flow is /passport/send_activation_code/
with the obfuscated body. That combination has not been tried yet.

    python tools/probe_activation.py --mobile 138xxxxxxxx
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

import requests  # noqa: E402

from doubao_client import passport_mix as pm  # noqa: E402
from doubao_client.countries import dial_code  # noqa: E402
from doubao_client.session import Session  # noqa: E402
from probe_bisect import CURL, browser_parts  # noqa: E402

BASE = "https://www.doubao.com"
AID = 497858

# x8 table (the web-login service in module J0h)
PATHS = [
    "/passport/send_activation_code/",
    "/passport/send_activation_code/v2/",
]


def jssdk_params(language: str = "zh") -> dict[str, str]:
    return {
        "passport_jssdk_version": "5.4.1",
        "passport_jssdk_type": "lite",
        "is_from_ttaccountsdk": "1",
        "aid": str(AID),
        "language": language,
        "account_app_language": "zh-CN",
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mobile", required=True)
    ap.add_argument("--country", default="CN")
    ap.add_argument("--type", type=int, default=7)
    args = ap.parse_args()

    local = "".join(ch for ch in args.mobile if ch.isdigit())
    dial = dial_code(args.country) or "86"
    mobile = local if dial == "86" else "%s %s" % (dial, local)

    body = pm.send_code_body(mobile, args.type)
    print("mobile:", mobile)
    print("body  :", json.dumps(body))

    bheaders, bcookies, burl = browser_parts(CURL)
    sess = Session.load()
    merged = dict(sess.cookies)
    merged.update(bcookies)
    q = dict(p.split("=", 1) for p in burl.split("?", 1)[1].split("&") if "=" in p) \
        if "?" in burl else {}
    q.pop("real_aid", None)
    q.update(jssdk_params())
    qs = "&".join("%s=%s" % kv for kv in q.items())

    headers = {
        "User-Agent": bheaders.get("User-Agent", ""),
        "Accept": "application/json",
        "Accept-Language": "zh-CN,zh;q=0.9",
        "Content-Type": "application/json",
        "Referer": BASE + "/chat/",
        "Origin": BASE,
    }
    r = requests.get(BASE + "/passport/safe/csrf_token?" + qs,
                     headers=headers, cookies=merged, timeout=30)
    try:
        token = (r.json().get("data") or {}).get("passport_csrf_token") or ""
    except Exception:
        token = ""
    print("csrf  :", "ok" if token else "missing")
    if token:
        headers["x-tt-passport-csrf-token"] = token
        merged["passport_csrf_token"] = token

    for path in PATHS:
        url = BASE + path + "?" + qs
        try:
            resp = requests.post(url, headers=headers, cookies=merged,
                                 data=json.dumps(body).encode(), timeout=40)
        except Exception as e:
            print("%-38s EXC %s" % (path, e))
            continue
        code = msg = ""
        try:
            d = resp.json()
            inner = d.get("data") or {}
            code = inner.get("error_code", "") or d.get("error_code", "")
            msg = inner.get("description", "") or d.get("message", "")
        except Exception:
            msg = (resp.text or "")[:60]
        verdict = "ACCEPTED" if str(code) in ("0", "1105") else ""
        print("%-38s code=%-7s %-28s %s" % (path, code, str(msg)[:28], verdict))
        if verdict:
            return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
