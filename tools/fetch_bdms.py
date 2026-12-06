"""Fetch bdms.js — the web security SDK that actually signs passport requests.

sdk-glue resolves it as:
    https://lf-c-flwb.bytetos.com/obj/rc-client-security/web/stable/<bdmsVersion>/bdms.js
    https://lf-headquarters-speed.yhgfb-cn-static.com/.../<bdmsVersion>/bdms.js
with bdmsVersion = 1.0.1.20-alpha.03 (from _sdkGlueVersionMap).

Vendor code, so it is not committed; this only caches it for local runs.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import requests

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "signer" / "vendor" / "web-bdms.js"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/147.0.0.0 Safari/537.36")

VERSION = "1.0.1.20-alpha.03"
SOURCES = [
    "https://lf-c-flwb.bytetos.com/obj/rc-client-security/web/stable/%s/bdms.js" % VERSION,
    "https://lf-headquarters-speed.yhgfb-cn-static.com/obj/rc-client-security/web/stable/%s/bdms.js" % VERSION,
]


def main() -> int:
    if OUT.exists() and OUT.stat().st_size > 10_000:
        print("already present:", OUT.stat().st_size, "bytes")
        return 0
    for url in SOURCES:
        try:
            r = requests.get(url, timeout=60, headers={"User-Agent": UA,
                                                       "Referer": "https://www.doubao.com/"})
        except Exception as e:
            print("fail %s: %s" % (url[:60], str(e)[:60]))
            continue
        print("%-64s HTTP %s  %d bytes" % (url[:64], r.status_code, len(r.content)))
        if r.status_code == 200 and len(r.content) > 10_000:
            OUT.parent.mkdir(parents=True, exist_ok=True)
            OUT.write_bytes(r.content)
            print("saved:", OUT)
            return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
