"""Full trace of the passport login request, with every step logged.

The user asked for logs instead of inference. This prints each stage and its exact
result:

  1. csrf token: status, cookie before/after, token length
  2. cookie jar contents (names only)
  3. the request that gets built: url, query, headers, body
  4. the response: status, headers, parsed error_code
  5. for a 16 (app not permitted), whether the token was even accepted

    python tools/probe_trace.py --mobile 138xxxxxxxx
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
PATH = "/passport/send_activation_code/"


def short(v: str, n: int = 12) -> str:
    v = str(v)
    return v if len(v) <= n * 2 else v[:n] + "…(%d)" % len(v)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mobile", required=True)
    ap.add_argument("--country", default="CN")
    args = ap.parse_args()

    local = "".join(ch for ch in args.mobile if ch.isdigit())
    dial = dial_code(args.country) or "86"
    mobile = local if dial == "86" else "%s %s" % (dial, local)

    bheaders, bcookies, burl = browser_parts(CURL)
    sess = Session.load()
    jar = dict(sess.cookies)
    jar.update(bcookies)

    print("=== 1. cookies ===")
    print("  from session:", sorted(sess.cookies))
    print("  from cURL   :", sorted(bcookies))
    print("  merged count:", len(jar))
    for key in ("sessionid", "passport_csrf_token", "ttwid"):
        print("  %-22s %s" % (key, short(jar.get(key, "(none)"))))

    base_q = dict(p.split("=", 1) for p in burl.split("?", 1)[1].split("&") if "=" in p) \
        if "?" in burl else {}
    base_q.pop("real_aid", None)

    sig = ps.sign_path(PATH)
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
        "Origin": BASE,
        "Referer": BASE + "/chat/",
    }

    print("\n=== 2. csrf ===")
    try:
        r = requests.get(BASE + "/passport/safe/csrf_token?" + qs,
                         headers=headers, cookies=jar, timeout=25)
        print("  status:", r.status_code)
        print("  set-cookie:", [c.split("=")[0] for c in
                                (r.headers.get("set-cookie") or "").split(",")])
        jar.update(r.cookies.get_dict())
        data = r.json().get("data") or {}
        token = data.get("passport_csrf_token") or ""
        print("  token:", short(token) if token else "(none)")
        print("  message:", r.json().get("message"))
    except Exception as e:
        print("  FAILED:", e)
        token = ""

    if token:
        jar["passport_csrf_token"] = token
        headers["x-tt-passport-csrf-token"] = token

    print("\n=== 3. request ===")
    body = json.dumps(pm.send_code_body(mobile), ensure_ascii=False)
    print("  POST", PATH)
    print("  aid      :", ps.AID, "| ts:", sig["ts"])
    print("  signature:", short(sig["x-tt-passport-aid-sign"], 16))
    print("  csrf hdr :", short(headers.get("x-tt-passport-csrf-token", "(none)")))
    print("  body     :", body)
    print("  query keys:", sorted(q.keys()))

    headers["x-tt-passport-aid-sign"] = sig["x-tt-passport-aid-sign"]
    print("\n=== 4. response ===")
    try:
        resp = requests.post(BASE + PATH + "?" + qs, headers=headers, cookies=jar,
                             data=body.encode(), timeout=40)
        print("  status:", resp.status_code)
        print("  logid :", resp.headers.get("x-tt-logid"))
        text = resp.text or ""
        print("  body  :", text[:400].replace("\n", " "))
        try:
            d = resp.json()
            inner = d.get("data") or {}
            print("  error_code:", inner.get("error_code", d.get("error_code")))
            print("  description:", inner.get("description", d.get("message")))
            for k in ("verify_center_decision_conf", "verify_ticket", "captcha",
                      "desc_url"):
                if inner.get(k):
                    print("  %s: present" % k)
        except Exception:
            print("  (not json)")
    except Exception as e:
        print("  FAILED:", e)

    print("\n=== 5. diagnosis ===")
    print("  16 = application not permitted.")
    print("  The aid in the request is the desktop client's (497858).")
    print("  If the web login uses a different aid, this is where it fails.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
