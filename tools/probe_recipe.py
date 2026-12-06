"""The complete passport request recipe, taken from the transport factory.

`uG` (e00092_94.js) builds every passport call; reading it end to end gives the
exact recipe, no guessing:

  1. axios instance: withCredentials, xsrfCookieName=passport_csrf_token,
     xsrfHeaderName=x-tt-passport-csrf-token, baseURL=host
  2. request interceptor A -> every request gets
         Content-Type: application/x-www-form-urlencoded
         Accept: application/json, text/javascript
         x-tt-passport-csrf-token: <cookie passport_csrf_token>
     and for POST, the body is the obfuscated payload serialised as a form
     (`encodeURIComponent(k)=encodeURIComponent(v)` joined with `&`)
  3. request interceptor B -> params always gain
         passport_jssdk_version: "5.4.1"     <- NOT 5.1.3, which I had used
         passport_jssdk_type: "lite"
         is_from_ttaccountsdk: 1
         aid, language, account_app_language
         ...caller params, ...generalParams

So: obfuscated body as a form, plus that query block.

    python tools/probe_recipe.py --mobile 138xxxxxxxx
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from urllib.parse import quote, urlencode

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
SEND = "/passport/web/send_code/"
AID = 497858


def jssdk_params(language: str = "zh") -> dict[str, str]:
    return {
        "passport_jssdk_version": "5.4.1",
        "passport_jssdk_type": "lite",
        "is_from_ttaccountsdk": "1",
        "aid": str(AID),
        "language": language,
        "account_app_language": "zh-CN",
    }


def form_encode(payload: dict) -> str:
    """The transport's own serialiser: encodeURIComponent on key and value."""
    parts = []
    for k, v in payload.items():
        if v is None:
            continue
        if isinstance(v, (dict, list)):
            v = json.dumps(v, separators=(",", ":"))
        parts.append("%s=%s" % (quote(str(k), safe=""), quote(str(v), safe="")))
    return "&".join(parts)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mobile", required=True)
    ap.add_argument("--country", default="CN")
    args = ap.parse_args()

    local = "".join(ch for ch in args.mobile if ch.isdigit())
    dial = dial_code(args.country) or "86"
    mobile = local if dial == "86" else "%s %s" % (dial, local)

    body_obj = pm.send_code_body(mobile)
    body = form_encode(body_obj)
    print("mobile       :", mobile)
    print("obfuscated   :", json.dumps(body_obj))
    print("form body    :", body)

    bheaders, bcookies, burl = browser_parts(CURL)
    sess = Session.load()
    merged = dict(sess.cookies)
    merged.update(bcookies)

    q = dict(p.split("=", 1) for p in burl.split("?", 1)[1].split("&") if "=" in p) \
        if "?" in burl else {}
    q.pop("real_aid", None)
    q.update(jssdk_params())

    headers = {
        "User-Agent": bheaders.get("User-Agent", ""),
        "Accept": "application/json, text/javascript",
        "Accept-Language": "zh-CN,zh;q=0.9",
        "Content-Type": "application/x-www-form-urlencoded",
        "Referer": BASE + "/chat/",
        "Origin": BASE,
    }
    qs = "&".join("%s=%s" % kv for kv in q.items())

    # csrf, same shape
    r = requests.get(BASE + "/passport/safe/csrf_token?" + qs,
                     headers=headers, cookies=merged, timeout=30)
    try:
        token = (r.json().get("data") or {}).get("passport_csrf_token") or ""
    except Exception:
        token = ""
    print("csrf         :", "ok" if token else "missing")
    if token:
        headers["x-tt-passport-csrf-token"] = token
        merged["passport_csrf_token"] = token

    resp = requests.post(BASE + SEND + "?" + qs, headers=headers, cookies=merged,
                         data=body.encode(), timeout=40)
    code = msg = ""
    try:
        d = resp.json()
        inner = d.get("data") or {}
        code = inner.get("error_code", "") or d.get("error_code", "")
        msg = inner.get("description", "") or d.get("message", "")
    except Exception:
        msg = (resp.text or "")[:80]
    print("\ncode=%-7s %s" % (code, str(msg)[:40]))
    print("raw:", json.dumps(d if 'd' in dir() else {}, ensure_ascii=False)[:300])
    return 0 if str(code) in ("0", "1105") else 1


if __name__ == "__main__":
    raise SystemExit(main())
