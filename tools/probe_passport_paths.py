"""Resolve the passport endpoint constants to real paths, from the bundle.

The SDK code refers to `o.oO.SEND_MOBILE_CODE` / `o.P0.SMS_LOGIN` — i.e. an
object whose values are paths. Find that table and print the mapping, so the
paths are read rather than guessed.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(r"F:\Doubao_sandbox\recon\bizpak")
KEYS = ["SEND_MOBILE_CODE", "CHECK_MOBILE_CODE", "SMS_LOGIN", "AUTH_LOGIN",
        "BIND_WITH_MOBILE_LOGIN", "REGISTER_MOBILE_USER"]

for f in sorted(ROOT.glob("*.js")):
    try:
        text = f.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        continue
    if "SEND_MOBILE_CODE" not in text:
        continue
    # the table is written as  SEND_MOBILE_CODE:"/passport/..."  (or '..')
    for key in KEYS:
        for m in re.finditer(key + r"\s*:\s*([\"'])([^\"']{4,120})\1", text):
            print("%-26s -> %s   (%s)" % (key, m.group(2), f.name))
            break
    else:
        continue
    break
else:
    print("no direct mapping found; dumping raw contexts instead")
    for f in sorted(ROOT.glob("*.js")):
        try:
            text = f.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        i = text.find("SEND_MOBILE_CODE")
        if i < 0:
            continue
        for m in re.finditer("SEND_MOBILE_CODE", text):
            seg = re.sub(r"\s+", " ", text[max(0, m.start() - 260): m.start() + 260])
            print("\n%s @%d: %s" % (f.name, m.start(), seg[:460]))
            break
        break
