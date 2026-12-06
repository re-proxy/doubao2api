"""What does the passport SDK take as `aid`?

`createPassportSDK()` builds options from:
    e = (0,z.H)()                      // module "pv"
    o = assign({device_platform}, generalSDKParams, (0,F.P)())   // module "ow"
    aid: passinSDKConfig?.aid ?? uniParamsManager.getParam("aid")

So the aid is a *client constant*, not the web one. Print the "pv" and "ow"
modules to see what they contribute.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

SRC = Path(r"F:\Doubao_sandbox\recon\bizpak\e00128_130.js")
text = SRC.read_text(encoding="utf-8", errors="ignore")
print("bytes:", len(text))

for marker in ('"pv"', '"ow"', 'getGeneralSDKParams'):
    for m in list(re.finditer(re.escape(marker), text))[:2]:
        seg = re.sub(r"\s+", " ", text[max(0, m.start() - 180): m.start() + 620])
        print("\n=== %s @%d ===" % (marker, m.start()))
        print(seg[:760])

# aid defaults anywhere in the bundle family
print("\n=== aid defaults ===")
for m in list(re.finditer(r"aid\s*[:=]\s*[\"']?\d{4,10}", text))[:8]:
    seg = re.sub(r"\s+", " ", text[max(0, m.start() - 120): m.start() + 160])
    print("  @%d %s" % (m.start(), seg[:280]))
