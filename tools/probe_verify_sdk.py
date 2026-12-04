"""Fetch the vendor captcha SDK and report its public surface.

Decides whether a server can hand a slide challenge to the *user's* browser and
get a ticket back (which is the only design that fits a remote/headless deploy).

    python tools/probe_verify_sdk.py
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

import requests  # noqa: E402

CDN = ("https://lf-cdn-tos.bytescm.com/obj/static/secsdk-captcha/cn2/2.21.2/captcha.js")
OUT = Path(__file__).resolve().parent.parent / "captcha_probe.js"


def main() -> int:
    r = requests.get(CDN, timeout=40, headers={"User-Agent": "Mozilla/5.0"})
    print("GET captcha.js ->", r.status_code, len(r.content), "bytes",
          r.headers.get("content-type"))
    if r.status_code != 200:
        print("cannot fetch the SDK; the design below would need another host")
        return 1
    text = r.text
    OUT.write_text(text, encoding="utf-8", errors="replace")

    # what does it put on window?
    names = set()
    for m in re.finditer(r"(?:window|self|globalThis)\.([A-Za-z_$][\w$]{2,30})\s*=", text):
        names.add(m.group(1))
    print("\nglobals assigned:", ", ".join(sorted(names)[:25]) or "(none found)")

    for key in ("verify", "captcha", "secsdk", "verifycenter", "initverify"):
        hits = [m.start() for m in re.finditer(key, text, re.I)][:3]
        print("  %-14s %d hits %s" % (key, len(re.findall(key, text, re.I)), hits))

    # callback-ish API names
    for pat in (r"onSuccess", r"onShow", r"onClose", r"onError", r"ticket",
                r"verify_ticket", r"init\s*\(", r"show\s*\("):
        print("  %-14s %d" % (pat, len(re.findall(pat, text))))

    print("\nsaved ->", OUT.name)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
