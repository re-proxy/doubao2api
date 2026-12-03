"""Probe passport SMS/login endpoints WITHOUT sending anything.

Cheap discovery: seed cookies, fetch a csrf token, then call each candidate
endpoint with no (or dummy) parameters and print the upstream error. A JSON
`error_code` tells us the route exists and what it wants; a 404 tells us it
doesn't.

    python tools/probe_sms.py

Nothing is sent to a phone: every request deliberately omits `mobile`/`code`.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

import requests  # noqa: E402

from doubao_client import params  # noqa: E402
from doubao_client.session import Session  # noqa: E402

BASE = params.BASE_URL

CANDIDATES = [
    ("GET", "/passport/safe/csrf_token/"),
    ("GET", "/passport/web/get_qrcode/"),
    ("POST", "/passport/mobile/send_code/v1/"),
    ("POST", "/passport/web/sms/send_code/"),
    ("POST", "/passport/open/send_code"),
    ("POST", "/passport/web/login/"),
    ("POST", "/passport/mobile/validate_code/"),
    ("POST", "/passport/auth/login/"),
    ("GET", "/passport/account/info/v2/"),
    ("POST", "/passport/web/check_qrconnect/"),
]


def main() -> int:
    sess = Session.load()
    http = requests.Session()
    http.headers.update(params.common_headers(sess))
    http.headers["Accept"] = "application/json, text/plain, */*"

    r = http.get(BASE + "/chat/", timeout=20)
    print("seed /chat/ ->", r.status_code)
    sess.cookies.update({c.name: c.value for c in http.cookies})

    q = dict(params.common_params(sess))
    q.pop("real_aid", None)          # passport rejects it: error_code=22 非法应用

    csrf = ""
    r = http.get(BASE + "/passport/safe/csrf_token/", params=q, timeout=20)
    print("csrf ->", r.status_code, r.text[:200].replace("\n", " "))
    try:
        csrf = (r.json().get("data") or {}).get("passport_csrf_token") or ""
    except Exception:
        pass
    headers = {}
    if csrf:
        headers["x-tt-passport-csrf-token"] = csrf
    print("csrf token:", "present" if csrf else "MISSING")

    for method, path in CANDIDATES:
        url = BASE + path
        try:
            if method == "GET":
                resp = http.get(url, params=q, headers=headers, timeout=20)
            else:
                resp = http.post(url, params=q, headers=headers,
                                 json={}, timeout=20)
        except Exception as e:
            print("%-4s %-42s EXC %s" % (method, path, e))
            continue
        body = (resp.text or "").replace("\n", " ")[:220]
        code = msg = ""
        try:
            d = resp.json()
            data = d.get("data") if isinstance(d, dict) else {}
            if isinstance(data, dict):
                code = data.get("error_code", "")
                msg = (data.get("description") or data.get("message") or "")[:60]
            if not code and isinstance(d, dict):
                code = d.get("error_code", "")
                msg = (d.get("message") or "")[:60]
        except Exception:
            pass
        print("%-4s %-42s %s  code=%-6s %s" % (method, path, resp.status_code, code, msg))
        if not code and not msg:
            print("        body:", body)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
