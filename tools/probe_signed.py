"""Send the signed passport request.

Everything the client does for `sendCode` is now reproduced:
  * obfuscated body (proven against the SDK)
  * form/JSON content type, jssdk query params (5.4.1 / lite / is_from_ttaccountsdk)
  * csrf header
  * x-tt-passport-aid-sign + ts, computed from the hard-coded appKey

    python tools/probe_signed.py --mobile 138xxxxxxxx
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
from doubao_client import passport_sign as ps  # noqa: E402
from doubao_client.countries import dial_code  # noqa: E402
from doubao_client.session import Session  # noqa: E402
from probe_bisect import CURL, browser_parts  # noqa: E402

BASE = "https://www.doubao.com"
PATHS = [
    "/passport/send_activation_code/",
    "/passport/web/send_code/",
    "/passport/aff/web/mobile/send_code/",
]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mobile", required=True)
    ap.add_argument("--country", default="CN")
    args = ap.parse_args()

    local = "".join(ch for ch in args.mobile if ch.isdigit())
    dial = dial_code(args.country) or "86"
    mobile = local if dial == "86" else "%s %s" % (dial, local)
    body = json.dumps(pm.send_code_body(mobile), ensure_ascii=False)
    print("mobile:", mobile)
    print("body  :", body)

    bheaders, bcookies, burl = browser_parts(CURL)
    sess = Session.load()
    merged = dict(sess.cookies)
    merged.update(bcookies)
    base_q = dict(p.split("=", 1) for p in burl.split("?", 1)[1].split("&") if "=" in p) \
        if "?" in burl else {}
    base_q.pop("real_aid", None)

    for path in PATHS:
        sig = ps.sign_path(path)
        q = dict(base_q)
        q.update({
            "passport_jssdk_version": "5.4.1",
            "passport_jssdk_type": "lite",
            "is_from_ttaccountsdk": "1",
            "aid": str(ps.AID),
            "language": "zh",
            "account_app_language": "zh-CN",
            "ts": sig["ts"],
        })
        qs = "&".join("%s=%s" % kv for kv in q.items())

        headers = {
            "User-Agent": bheaders.get("User-Agent", ""),
            "Accept": "application/json",
            "Content-Type": "application/json",
            "Referer": BASE + "/chat/",
            "Origin": BASE,
            "x-tt-passport-aid-sign": sig["x-tt-passport-aid-sign"],
        }
        # csrf
        try:
            r = requests.get(BASE + "/passport/safe/csrf_token?" + qs,
                             headers={k: v for k, v in headers.items()
                                      if k != "x-tt-passport-aid-sign"},
                             cookies=merged, timeout=25)
            token = (r.json().get("data") or {}).get("passport_csrf_token") or ""
        except Exception:
            token = ""
        if token:
            headers["x-tt-passport-csrf-token"] = token
            merged["passport_csrf_token"] = token

        try:
            resp = requests.post(BASE + path + "?" + qs, headers=headers,
                                 cookies=merged, data=body.encode(), timeout=40)
            d = resp.json()
            inner = d.get("data") or {}
            code = inner.get("error_code", "") or d.get("error_code", "")
            msg = inner.get("description", "") or d.get("message", "")
        except Exception as e:
            code, msg = "EXC", str(e)[:40]
        mark = " <== ACCEPTED" if str(code) in ("0", "1105") else ""
        print("  %-38s code=%-7s %-24s%s" % (path, code, str(msg)[:24], mark))
        if mark:
            print("\n>>> signed request accepted")
            return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
