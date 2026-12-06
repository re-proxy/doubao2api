"""Live test of the request shape captured from the client's transport.

Every field now matches signer/captured_request.json:
    jssdk_version 4.4.6 / type normal / account_app_language en-US
    sign + qs present
    plaintext form body
    x-tt-passport-trace-id + x-tt-passport-aid-sign

    python tools/probe_final.py --mobile 137xxxxxxxx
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

from doubao_client import passport_request as pr  # noqa: E402
from doubao_client.countries import dial_code  # noqa: E402
from doubao_client.session import Session  # noqa: E402
from probe_bisect import CURL, browser_parts  # noqa: E402

BASE = "https://www.doubao.com"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mobile", required=True)
    ap.add_argument("--country", default="CN")
    ap.add_argument("--new-account", action="store_true")
    args = ap.parse_args()

    local = "".join(ch for ch in args.mobile if ch.isdigit())
    dial = dial_code(args.country) or "86"
    mobile = local if dial == "86" else "%s %s" % (dial, local)
    code_type = 34 if args.new_account else 7

    bheaders, bcookies, burl = browser_parts(CURL)
    sess = Session.load()
    jar = dict(sess.cookies)
    jar.update(bcookies)
    device = jar.get("passport_web_did") or sess.device_id or ""

    extra_q = dict(p.split("=", 1) for p in burl.split("?", 1)[1].split("&") if "=" in p) \
        if "?" in burl else {}
    extra_q.pop("real_aid", None)
    # the desktop query params must NOT be forwarded; the client sends only its own
    for key in ("device_id", "device_platform", "doubao_device_platform",
                "doubao_pc_version", "pc_version", "pkg_type", "samantha_web",
                "tea_uuid", "use-olympus-account", "version_code", "web_id",
                "web_platform", "web_tab_id", "os", "region", "sys_region", "aid"):
        extra_q.pop(key, None)

    # csrf first
    csrf_params = {
        "passport_jssdk_version": pr.SDK_VERSION,
        "passport_jssdk_type": pr.SDK_TYPE,
        "is_from_ttaccountsdk": 1,
        "aid": pr.AID,
        "language": "zh",
        "account_app_language": "en-US",
        "device_platform": "web",
    }
    csrf_url = BASE + "/passport/safe/csrf_token?" + "&".join(
        "%s=%s" % kv for kv in {**extra_q, **csrf_params}.items())
    try:
        r = requests.get(csrf_url, cookies=jar, timeout=25,
                         headers={"User-Agent": bheaders.get("User-Agent", ""),
                                  "Accept": "application/json"})
        token = (r.json().get("data") or {}).get("passport_csrf_token") or ""
        jar.update(r.cookies.get_dict())
    except Exception as e:
        print("csrf failed:", e)
        token = ""
    print("csrf:", "ok" if token else "MISSING", "| device:", (device or "(none)")[:18])

    req = pr.build_send_code(mobile, code_type, csrf_token=token, device_id=device)
    params = {**extra_q, **req["params"]}
    qs = "&".join("%s=%s" % (k, requests.utils.quote(str(v), safe=""))
                  for k, v in params.items() if v != "")
    headers = dict(req["headers"])
    headers["User-Agent"] = bheaders.get("User-Agent", "")
    headers["Origin"] = BASE
    headers["Referer"] = BASE + "/chat/"

    url = BASE + req["url"] + "?" + qs
    print("POST", req["url"])
    print("body:", req["body"])
    print("params:", ", ".join(sorted(params)))

    try:
        resp = requests.post(url, headers=headers, cookies=jar,
                             data=req["body"].encode(), timeout=40)
    except Exception as e:
        print("request failed:", e)
        return 1

    print("\nstatus:", resp.status_code, "| logid:", resp.headers.get("x-tt-logid"))
    text = (resp.text or "")[:300].replace("\n", " ")
    print("body:", text)
    try:
        d = resp.json()
        inner = d.get("data") or {}
        code = inner.get("error_code", d.get("error_code"))
        print("\nerror_code:", code)
        print("description:", inner.get("description", d.get("message")))
        if str(code) in ("0", "1105"):
            print("\n>>> ACCEPTED — the captured request shape is correct")
            return 0
    except Exception:
        pass
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
