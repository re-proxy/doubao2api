"""Send the body in the shape the SDK actually produces.

Evidence (e00128_130.js @43754):
    let { encryptParams: t } = await W();
    r = t({ json_str: JSON.stringify({ email }) }, ["json_str"])?.json_str

So the wire body is `{json_str: "<encrypted JSON>"}`, with `["json_str"]` as the
keep-list (the field that stays a named key). Whether the value is encrypted or
just serialised, the *shape* is `{json_str: "..."}` — and every body we sent so
far was flat `{mobile, type}`, which the server can only reject with 4 参数错误.

Try the shape first (plaintext JSON inside json_str), then a few nesting variants.

    python tools/probe_jsonstr_body.py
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

from doubao_client.session import Session  # noqa: E402
from probe_bisect import CURL, browser_parts  # noqa: E402

BASE = "https://www.doubao.com"
SEND = "/passport/aff/web/mobile/send_code/"
MOBILE = "13800000000"

INNER = {"mobile": MOBILE, "type": 7}

BODIES = {
    "json_str (stringified inner)": {"json_str": json.dumps(INNER)},
    "json_str + type": {"json_str": json.dumps(INNER), "type": 7},
    "json_str mobile at top": {"json_str": json.dumps(INNER), "mobile": MOBILE},
    "json_str base64": {"json_str": __import__("base64").b64encode(
        json.dumps(INNER).encode()).decode()},
    "json_str nested full": {"json_str": json.dumps(
        {"mobile": MOBILE, "type": 7, "is6Digits": 1})},
}


def main() -> int:
    bheaders, bcookies, burl = browser_parts(CURL)
    sess = Session.load()
    merged = dict(sess.cookies)
    merged.update(bcookies)
    q = dict(p.split("=", 1) for p in burl.split("?", 1)[1].split("&") if "=" in p) \
        if "?" in burl else {}
    q.pop("real_aid", None)
    qs = "&".join("%s=%s" % kv for kv in q.items())
    headers = dict(bheaders)
    headers["Content-Type"] = "application/json; encoding=utf-8"

    r = requests.get(BASE + "/passport/safe/csrf_token?" + qs,
                     headers=headers, cookies=merged, timeout=30)
    try:
        token = (r.json().get("data") or {}).get("passport_csrf_token") or ""
    except Exception:
        token = ""
    if token:
        headers["x-tt-passport-csrf-token"] = token
        merged["passport_csrf_token"] = token
    print("csrf:", "ok" if token else "missing", "\n")

    for label, body in BODIES.items():
        try:
            resp = requests.post(BASE + SEND + "?" + qs, headers=headers,
                                 cookies=merged, data=json.dumps(body).encode(),
                                 timeout=40)
        except Exception as e:
            print("%-30s EXC %s" % (label, e))
            continue
        code = msg = ""
        try:
            d = resp.json()
            inner = d.get("data") or {}
            code = inner.get("error_code", "") or d.get("error_code", "")
            msg = inner.get("description", "") or d.get("message", "")
        except Exception:
            msg = (resp.text or "")[:40]
        print("%-30s code=%-6s %s" % (label, code, str(msg)[:32]))
        time.sleep(3)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
