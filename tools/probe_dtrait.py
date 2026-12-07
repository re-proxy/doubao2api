"""Use the ticket_guard certificate to unlock the passport routes.

The handshake works:
    POST /passport/ticket_guard/get_client_cert/?aid=497858&type=trait&sdk_version=1.0.25
    body: server_data=1&need_session_dtrait=1
    -> 200 {"message":"success","data":{server_cert, server_sn,
                                        x-tt-session-dtrait-fe-url-version, ...}}

The response carries a session dtrait. The SDK caches the material under
"dtrait-sdk/s_sdk_server_cert_key" and then includes the derived session header on
subsequent passport calls — that is the layer our requests were missing, and it
explains why send_code answered 3052 with an empty description.

This tool:
  1. performs the handshake and prints every field it returns
  2. retries /passport/web/send_code/ with the returned session headers attached
  3. reports whether the verdict changes

    python tools/probe_dtrait.py
"""

from __future__ import annotations

import json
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

from doubao_client import passport_request as pr  # noqa: E402
from doubao_client.session import Session  # noqa: E402
from probe_bisect import CURL, browser_parts  # noqa: E402

BASE = "https://www.doubao.com"
CERT = "/passport/ticket_guard/get_client_cert/"
SEND = "/passport/web/send_code/"
MOBILE = "13700000000"


def main() -> int:
    bheaders, bcookies, burl = browser_parts(CURL)
    jar = dict(Session.load().cookies)
    jar.update(bcookies)
    base_q = dict(p.split("=", 1) for p in burl.split("?", 1)[1].split("&") if "=" in p) \
        if "?" in burl else {}
    base_q.pop("real_aid", None)

    headers = {
        "User-Agent": bheaders.get("User-Agent", ""),
        "Accept": "application/json",
        "Content-Type": "application/x-www-form-urlencoded",
        "Referer": BASE + "/chat/",
        "Origin": BASE,
        "x-tt-passport-csrf-token": jar.get("passport_csrf_token", ""),
    }

    # ---- 1. handshake ---------------------------------------------------- #
    print("=== 1. ticket_guard handshake ===")
    q = {"aid": str(pr.AID), "type": "trait", "sdk_version": "1.0.25",
         "is_from_ttaccountsdk": "1"}
    r = requests.post(BASE + CERT + "?" + urlencode(q), headers=headers, cookies=jar,
                      data=urlencode({"server_data": "1",
                                      "need_session_dtrait": "1"}).encode(), timeout=40)
    print("  status:", r.status_code)
    jar.update(r.cookies.get_dict())

    d = r.json()
    data = d.get("data") or {}
    print("  message:", d.get("message"))
    print("  fields :", ", ".join(sorted(data)))

    session_headers: dict[str, str] = {}
    for key, value in data.items():
        low = key.lower()
        # session-dtrait fields come back both as JSON keys and as headers
        if low.startswith("x-tt-") or "dtrait" in low:
            session_headers[key] = str(value)
            shown = str(value)
            print("  %-40s %s" % (key, shown[:60] + ("…" if len(shown) > 60 else "")))
        elif key in ("server_cert", "server_sn"):
            print("  %-40s %d chars" % (key, len(str(value))))

    if not session_headers:
        print("\n  no session headers returned — dumping the whole payload for study")
        print(json.dumps(data, ensure_ascii=False)[:1200])

    # cookies set by the handshake also matter
    new_cookies = {k: v for k, v in jar.items()
                   if k not in Session.load().cookies}
    if new_cookies:
        print("\n  new cookies:", ", ".join(sorted(new_cookies)))

    # ---- 2. retry send_code with the session attached -------------------- #
    print("\n=== 2. send_code with the session dtrait ===")
    req = pr.build_send_code(MOBILE, 7, csrf_token=jar.get("passport_csrf_token", ""))
    params = {**req["params"]}
    qs = "&".join("%s=%s" % (k, requests.utils.quote(str(v), safe=""))
                  for k, v in params.items() if v != "")

    send_headers = dict(req["headers"])
    send_headers.update({"User-Agent": bheaders.get("User-Agent", ""),
                         "Origin": BASE, "Referer": BASE + "/chat/"})
    send_headers.update(session_headers)

    print("  extra headers:", ", ".join(session_headers) or "(none)")
    try:
        resp = requests.post(BASE + SEND + "?" + qs, headers=send_headers,
                             cookies=jar, data=req["body"].encode(), timeout=40)
        out = resp.json()
        inner = out.get("data") or {}
        code = inner.get("error_code", out.get("error_code"))
        print("\n  verdict: code=%s %s"
              % (code, inner.get("description") or out.get("message")))
        print("  raw:", resp.text[:260])
        if str(code) in ("0", "1105"):
            print("\n  >>> ACCEPTED — send-code is unlocked")
            return 0
        print("\n  still refused; the dtrait alone is not sufficient")
    except Exception as e:
        print("  failed:", e)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
