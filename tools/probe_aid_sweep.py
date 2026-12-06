"""Which aid do the passport endpoints accept?

Every SMS route returns 16 该应用无权限 with aid=497858 (the desktop client's).
The web passport flow uses its own aid. Try the known web aid values and see
which one the send-code route accepts — `mobile` is omitted so nothing is sent.

    python tools/probe_aid_sweep.py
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
PATH = "/passport/send_activation_code/"

# 497858 = desktop client (from manifest.json / biz.pak).
# The rest are the common ByteDance web aid values seen across doubao endpoints.
AIDS = ["497858", "4178", "999672", "3076", "1837795", "1349"]


def main() -> int:
    bheaders, bcookies, burl = browser_parts(CURL)
    sess = Session.load()
    merged = dict(sess.cookies)
    merged.update(bcookies)
    base_q = dict(p.split("=", 1) for p in burl.split("?", 1)[1].split("&") if "=" in p) \
        if "?" in burl else {}

    headers = dict(bheaders)
    headers["Content-Type"] = "application/json; encoding=utf-8"

    for aid in AIDS:
        q = dict(base_q)
        q["aid"] = aid
        url = BASE + PATH + "?" + "&".join("%s=%s" % kv for kv in q.items())
        try:
            r = requests.post(url, headers=headers, cookies=merged,
                              data=json.dumps({"type": 7}).encode(), timeout=40)
        except Exception as e:
            print("aid=%-10s EXC %s" % (aid, e))
            continue
        code = msg = ""
        try:
            d = r.json()
            inner = d.get("data") or {}
            code = inner.get("error_code", "")
            msg = inner.get("description", "")
        except Exception:
            msg = (r.text or "")[:40]
        print("aid=%-10s http=%-3s code=%-7s %s" % (aid, r.status_code, code, str(msg)[:32]))
        time.sleep(3)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
