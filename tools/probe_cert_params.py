"""The ticket_guard handshake: find out which parameter it wants.

Measured:
    POST /passport/ticket_guard/get_client_cert/  -> {"error_code": 3, "description": "缺少参数"}
    GET  /passport/ticket_guard/                  -> 16 该应用无权限

Code 3 means the route IS open to us and a required field is missing — a completely
different situation from the 3052/16 walls. The bundle registers this endpoint as

    module e06377_7118:
        cz: "/passport/ticket_guard/get_client_cert/"
        zq: "dtrait-sdk/s_sdk_server_cert_key"
        uc: { <RSA public key>, edgeVersion: "d0", dTraitVersion: "0" }
        Mr: 3000

and its caller passes `?aid=<n>&type=trait&sdk_version=1.0.25&is_from_ttaccountsdk=1`
with the form body `server_data=1&need_session_dtrait=1`.

So the required params are likely that exact query + body. Reproduce it verbatim.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from urllib.parse import urlencode

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

import requests  # noqa: E402

from doubao_client.session import Session  # noqa: E402
from probe_bisect import CURL, browser_parts  # noqa: E402

BASE = "https://www.doubao.com"
PATH = "/passport/ticket_guard/get_client_cert/"


def main() -> int:
    bheaders, bcookies, burl = browser_parts(CURL)
    jar = dict(Session.load().cookies)
    jar.update(bcookies)
    base_q = dict(p.split("=", 1) for p in burl.split("?", 1)[1].split("&") if "=" in p) \
        if "?" in burl else {}
    base_q.pop("real_aid", None)

    # exactly what the bundle's caller uses
    query = {
        "aid": "497858",
        "type": "trait",
        "sdk_version": "1.0.25",
        "is_from_ttaccountsdk": "1",
    }
    body = {"server_data": "1", "need_session_dtrait": "1"}

    headers = {
        "User-Agent": bheaders.get("User-Agent", ""),
        "Accept": "application/json",
        "Content-Type": "application/x-www-form-urlencoded",
        "Referer": BASE + "/chat/",
        "Origin": BASE,
        "x-tt-passport-csrf-token": jar.get("passport_csrf_token", ""),
    }

    print("=== verbatim bundle call ===")
    url = BASE + PATH + "?" + urlencode(query)
    print("POST", PATH, "?", urlencode(query))
    print("body:", urlencode(body))
    try:
        r = requests.post(url, headers=headers, cookies=jar,
                          data=urlencode(body).encode(), timeout=40)
        print("status:", r.status_code)
        print("response:", r.text[:400])
    except Exception as e:
        print("failed:", e)

    # try a few query variants to learn which field is required
    print("\n=== varying the query ===")
    variants = [
        ("aid only", {"aid": "497858"}),
        ("aid+type", {"aid": "497858", "type": "trait"}),
        ("aid+type+sdk", {"aid": "497858", "type": "trait", "sdk_version": "1.0.25"}),
        ("full", query),
        ("with device_id", {**query, "device_id": str(jar.get("passport_web_did", ""))}),
    ]
    for label, q in variants:
        try:
            r = requests.post(BASE + PATH + "?" + urlencode(q), headers=headers,
                              cookies=jar, data=urlencode(body).encode(), timeout=30)
            d = r.json()
            inner = d.get("data") or {}
            print("  %-18s -> code=%-4s %s | keys=%s"
                  % (label, inner.get("error_code", d.get("error_code")),
                     str(inner.get("description") or d.get("message") or "")[:20],
                     ",".join(sorted(inner))[:60]))
        except Exception as e:
            print("  %-18s EXC %s" % (label, str(e)[:40]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
