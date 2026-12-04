"""Dump the FULL json of a captcha-gated passport call (no SMS is sent).

With no `mobile` the server rejects before any SMS is attempted, so this is safe
to run: we only want to see what the 1105 challenge hands back, because that is
what a human-facing slider page must be built around.

    python tools/probe_captcha.py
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
BROWSER_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/147.0.0.0 Safari/537.36")


def main() -> int:
    sess = Session.load()
    http = requests.Session()
    http.headers.update({
        "User-Agent": BROWSER_UA,
        "Accept": "application/json, text/plain, */*",
        "Accept-Language": "zh-CN,zh;q=0.9",
        "Referer": BASE + "/chat/",
        "Origin": BASE,
    })
    http.get(BASE + "/chat/", timeout=20)
    sess.cookies.update({c.name: c.value for c in http.cookies})

    q = {k: str(v) for k, v in params.common_params(sess).items()}
    q.pop("real_aid", None)

    r = http.get(BASE + "/passport/safe/csrf_token/", params=q, timeout=20)
    csrf = ((r.json().get("data") or {}).get("passport_csrf_token") or "")
    if csrf:
        http.headers["x-tt-passport-csrf-token"] = csrf
    print("csrf:", "present" if csrf else "MISSING")

    for path, body in (
        ("/passport/open/send_code", {}),
        ("/passport/open/send_code", {"type": 27, "is6Digits": 1}),
    ):
        resp = http.post(BASE + path, params=q, json=body, timeout=20)
        print("\n=== POST %s  body=%s  -> %s" % (path, body, resp.status_code))
        try:
            print(json.dumps(resp.json(), ensure_ascii=False, indent=2)[:2500])
        except Exception:
            print((resp.text or "")[:800])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
