"""What does the DESKTOP bundle actually instantiate?

The passport service class `B` (in e00128_130.js) reads
    aid: this.passinSDKConfig?.aid ?? uniParamsManager.getParam("aid")
so the desktop app must construct it somewhere with a concrete config. Find the
construction sites and the aid/device_platform they pass.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(r"F:\Doubao_sandbox\recon\bizpak")

NEEDLES = [
    "passinSDKConfig:",
    "new B(",
    "PassportService",
    "getGeneralSDKParams:",
]

for f in sorted(ROOT.glob("*.js")):
    try:
        text = f.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        continue
    for needle in NEEDLES:
        for m in list(re.finditer(re.escape(needle), text))[:1]:
            seg = re.sub(r"\s+", " ", text[max(0, m.start() - 400): m.start() + 500])
            print("\n=== %s | %s @%d ===" % (f.name, needle, m.start()))
            print(seg[:900])
