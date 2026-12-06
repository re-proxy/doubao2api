"""Send-code as an ANONYMOUS visitor.

Every probe so far reused the logged-in cookie jar (42 cookies incl. sessionid). The
passport server may well refuse to issue a code for an already-authenticated session —
which would explain a bare 3052 with an empty description.

Test matrix: route x {logged-in jar, anonymous jar}. Only the cookie jar changes.

    python tools/probe_anon.py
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

from doubao_client import passport_request as pr  # noqa: E402
from doubao_client.session import Session  # noqa: E402
from probe_bisect import CURL, browser_parts  # noqa: E402

BASE = "https://www.doubao.com"
MOBILE = "13700000000"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/147.0.0.0 Safari/537.36")

ROUTES = [
    ("r8", "/passport/web/send_code/"),
    ("P0", "/passport/aff/web/mobile/send_code/"),
    ("oO", "/passport/mobile/send_code/"),
]


def bootstrap(jar: dict[str, str]) -> tuple[dict[str, str], str]:
    """Get a csrf token for this jar, returning (jar, token)."""
    headers = {"User-Agent": UA, "Accept": "application/json",
               "Referer": BASE + "/chat/", "Origin": BASE}
    q = {"aid": str(pr.AID), "passport_jssdk_version": pr.SDK_VERSION,
         "passport_jssdk_type": pr.SDK_TYPE, "is_from_ttaccountsdk": "1",
         "language": "zh", "account_app_language": "en-US",
         "device_platform": "web"}
    qs = "&".join("%s=%s" % kv for kv in q.items())
    r = requests.get(BASE + "/passport/safe/csrf_token?" + qs, headers=headers,
                     cookies=jar, timeout=25)
    jar = dict(jar)
    jar.update(r.cookies.get_dict())
    try:
        token = (r.json().get("data") or {}).get("passport_csrf_token") or ""
    except Exception:
        token = ""
    return jar, token


def send(path: str, jar: dict[str, str], token: str) -> tuple[str, str]:
    req = pr.build_send_code(MOBILE, 7, csrf_token=token)
    params = req["params"]
    qs = "&".join("%s=%s" % (k, requests.utils.quote(str(v), safe=""))
                  for k, v in params.items() if v != "")
    headers = dict(req["headers"])
    headers.update({"User-Agent": UA, "Origin": BASE, "Referer": BASE + "/chat/"})
    resp = requests.post(BASE + path + "?" + qs, headers=headers, cookies=jar,
                         data=req["body"].encode(), timeout=40)
    d = resp.json()
    inner = d.get("data") or {}
    return (str(inner.get("error_code", d.get("error_code"))),
            str(inner.get("description") or d.get("message") or "")[:24])


def main() -> int:
    bheaders, bcookies, _ = browser_parts(CURL)
    logged = dict(Session.load().cookies)
    logged.update(bcookies)

    print("logged-in jar :", len(logged), "cookies,",
          "sessionid=" + ("yes" if logged.get("sessionid") else "no"))
    anon: dict[str, str] = {}

    for label, jar, name in (("logged-in", logged, "LOGGED"), ("anonymous", anon, "ANON")):
        j, token = bootstrap(dict(jar))
        print("\n== %s (csrf %s, %d cookies) =="
              % (name, "ok" if token else "MISSING", len(j)))
        for tag, path in ROUTES:
            try:
                code, desc = send(path, j, token)
            except Exception as e:
                code, desc = "EXC", str(e)[:24]
            mark = "  <== different!" if name == "ANON" and code not in ("3052", "4", "16") else ""
            print("  %-4s %-38s -> %-6s %s%s" % (tag, path, code, desc, mark))
            time.sleep(5)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
