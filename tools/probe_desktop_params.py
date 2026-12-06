"""Add the desktop SDK's own general params to the request.

The desktop bootstrap builds passport with:
    getGeneralSDKParams: async () => {
        let [did, iid] = [await eP("deviceId"),
                          (version >= 1.76.0) ? await eP("iid") : ""];
        return { did, device_id: did, iid };
    }
    passportSDKConfig: { host, captchaOptions: { fp: `verify_${device_id}` },
                         requestInterceptors: [... sets x-tt-passport-csrf-token ] }

Those merge into the SDK options and get applied to every request. We have been
replaying the *browser* query string instead, which says device_platform=web.

So the missing piece may not be a body field at all — it may be that the aff route
expects the desktop identity (device_platform=desktop, iid, did) in the query.

    python tools/probe_desktop_params.py
"""

from __future__ import annotations

import json
import re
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


def main() -> int:
    bheaders, bcookies, burl = browser_parts(CURL)
    sess = Session.load()
    merged = dict(sess.cookies)
    merged.update(bcookies)

    base_q = dict(p.split("=", 1) for p in burl.split("?", 1)[1].split("&") if "=" in p) \
        if "?" in burl else {}
    base_q.pop("real_aid", None)
    device_id = base_q.get("device_id", "")

    headers = dict(bheaders)
    headers["Content-Type"] = "application/json; encoding=utf-8"

    variants = {
        "browser query (baseline)": {},
        "+ device_platform=desktop": {"device_platform": "desktop"},
        "+ iid": {"iid": device_id},
        "+ did": {"did": device_id},
        "+ iid + did": {"iid": device_id, "did": device_id},
        "desktop + iid + did": {"device_platform": "desktop",
                                "iid": device_id, "did": device_id},
        "desktop + iid + fp": {"device_platform": "desktop", "iid": device_id,
                               "fp": "verify_%s" % device_id},
        "desktop full": {"device_platform": "desktop", "iid": device_id,
                         "did": device_id, "fp": "verify_%s" % device_id,
                         "os": "windows"},
    }

    # one csrf token, reused
    q = dict(base_q)
    qs = "&".join("%s=%s" % kv for kv in q.items())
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

    for label, extra in variants.items():
        q = dict(base_q)
        q.update(extra)
        qs = "&".join("%s=%s" % kv for kv in q.items())
        body = {"mobile": MOBILE, "type": 7}
        try:
            resp = requests.post(BASE + SEND + "?" + qs, headers=headers,
                                 cookies=merged, data=json.dumps(body).encode(),
                                 timeout=40)
        except Exception as e:
            print("%-28s EXC %s" % (label, e))
            continue
        code = msg = ""
        try:
            d = resp.json()
            inner = d.get("data") or {}
            code = inner.get("error_code", "") or d.get("error_code", "")
            msg = inner.get("description", "") or d.get("message", "")
        except Exception:
            msg = (resp.text or "")[:40]
        print("%-28s code=%-6s %s" % (label, code, str(msg)[:34]))
        time.sleep(3)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
