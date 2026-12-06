"""Decide whether 1003 is a real format check by feeding an obviously invalid number.

With the obfuscated body the server answers 1003 (手机号错误) — a business-level
verdict on `mobile`. If it is genuinely parsing the field, a malformed value must
produce a DIFFERENT code than a well-formed one. If both give 1003, the field is not
being read at all and the problem is elsewhere.

    python tools/probe_format_diff.py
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

from doubao_client import passport_mix as pm  # noqa: E402
from doubao_client import passport_request as pr  # noqa: E402
from doubao_client.session import Session  # noqa: E402
from probe_bisect import CURL, browser_parts  # noqa: E402

BASE = "https://www.doubao.com"
PATH = "/passport/web/send_code/"

# well-formed but unassigned, then deliberately broken
CASES = [
    ("well-formed", "13700000000"),
    ("too short", "1370000"),
    ("letters", "137abc0000"),
    ("11 zeros", "00000000000"),
    ("empty", ""),
]


def obfuscated_body(mobile: str, code_type: int = 7) -> str:
    """The body the desktop login service actually posts.

    login.sendCode does MF({mobile, type}, ["mobile","type"]) and the transport
    form-encodes the result, so the wire value is
        mix_mode=1&mobile=<hex>&type=<hex>
    """
    mixed = pm.mix({"mobile": mobile, "type": code_type}, ("mobile", "type"))
    order = ["mix_mode", "mobile", "type"]
    return "&".join("%s=%s" % (k, mixed[k]) for k in order if k in mixed)


def main() -> int:
    bheaders, bcookies, burl = browser_parts(CURL)
    sess = Session.load()
    jar = dict(sess.cookies)
    jar.update(bcookies)

    extra = dict(p.split("=", 1) for p in burl.split("?", 1)[1].split("&") if "=" in p) \
        if "?" in burl else {}
    for key in ("real_aid", "device_id", "device_platform", "doubao_device_platform",
                "doubao_pc_version", "pc_version", "pkg_type", "samantha_web",
                "tea_uuid", "use-olympus-account", "version_code", "web_id",
                "web_platform", "web_tab_id", "os", "region", "sys_region", "aid"):
        extra.pop(key, None)

    # csrf
    csrf_url = BASE + "/passport/safe/csrf_token?" + "&".join(
        "%s=%s" % kv for kv in {**extra, "aid": pr.AID,
                                "passport_jssdk_version": pr.SDK_VERSION}.items())
    try:
        r = requests.get(csrf_url, cookies=jar, timeout=25,
                         headers={"User-Agent": bheaders.get("User-Agent", ""),
                                  "Accept": "application/json"})
        token = (r.json().get("data") or {}).get("passport_csrf_token") or ""
        jar.update(r.cookies.get_dict())
    except Exception as e:
        print("csrf failed:", e)
        token = ""
    print("csrf:", "ok" if token else "MISSING", "\n")

    print("%-14s %-16s %-26s %s" % ("case", "mobile", "wire body", "verdict"))
    for label, mobile in CASES:
        body = obfuscated_body(mobile)
        req = pr.build_send_code(mobile, 7, csrf_token=token)
        # sign must cover the obfuscated body, not the plaintext one
        sign, qs = pr.sign_body(body)
        params = dict(req["params"])
        params["sign"] = sign
        params["qs"] = qs
        url = BASE + PATH + "?" + "&".join(
            "%s=%s" % (k, requests.utils.quote(str(v), safe=""))
            for k, v in {**extra, **params}.items() if v != "")

        headers = dict(req["headers"])
        headers["User-Agent"] = bheaders.get("User-Agent", "")
        headers["Origin"] = BASE
        headers["Referer"] = BASE + "/chat/"

        try:
            resp = requests.post(url, headers=headers, cookies=jar,
                                 data=body.encode(), timeout=40)
            d = resp.json()
            inner = d.get("data") or {}
            code = inner.get("error_code", d.get("error_code"))
            desc = inner.get("description", d.get("message"))
        except Exception as e:
            code, desc = "EXC", str(e)[:28]

        shown = body[:26] + ("…" if len(body) > 26 else "")
        print("%-14s %-16s %-26s %s %s"
              % (label, mobile or "(empty)", shown, code, str(desc)[:22]))
        if str(code) == "7":
            print("\nrate limited — stop")
            return 2
        time.sleep(6)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
