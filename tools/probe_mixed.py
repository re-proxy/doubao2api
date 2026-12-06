"""Send the obfuscated (mix_mode) body the client really posts.

`sendCode` wraps its payload through encryptParams, which obfuscates each listed
field as utf8-bytes-XOR-5-hex and adds mix_mode/fixed_mix_mode. We have been posting
plaintext, so the server saw an unreadable `mobile` and answered 手机号错误 whatever
we sent — including malformed numbers, which is the tell.

    python tools/probe_mixed.py --mobile 13800000000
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
SEND = "/passport/web/send_code/"
SEND_AFF = "/passport/aff/web/mobile/send_code/"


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
    print("obfuscated body:", json.dumps(body))

    bheaders, bcookies, burl = browser_parts(CURL)
    sess = Session.load()
    merged = dict(sess.cookies)
    merged.update(bcookies)
    q = dict(p.split("=", 1) for p in burl.split("?", 1)[1].split("&") if "=" in p) \
        if "?" in burl else {}
    q.pop("real_aid", None)
    # the jssdk always adds these
    q.update({
        "passport_jssdk_version": "5.1.3",
        "passport_jssdk_type": "lite",
        "is_from_ttaccountsdk": "1",
    })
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
    print("csrf:", "ok" if token else "missing")
    if token:
        headers["x-tt-passport-csrf-token"] = token
        merged["passport_csrf_token"] = token

    for path in (SEND, SEND_AFF):
        url = BASE + path + "?" + qs
        try:
            resp = requests.post(url, headers=headers, cookies=merged,
                                 data=json.dumps(body).encode(), timeout=40)
        except Exception as e:
            print(path, "EXC", e)
            continue
        code = msg = ""
        try:
            d = resp.json()
            inner = d.get("data") or {}
            code = inner.get("error_code", "") or d.get("error_code", "")
            msg = inner.get("description", "") or d.get("message", "")
        except Exception:
            msg = (resp.text or "")[:60]
        print("%-42s code=%-7s %s" % (path, code, str(msg)[:34]))
        if str(code) in ("0", "1105"):
            print("\n>>> ACCEPTED with the obfuscated body")
            return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
