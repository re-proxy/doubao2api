"""Who sets `passinSDKConfig`, and what aid does it carry?

`createPassportSDK()` does:
    aid: this.passinSDKConfig?.aid ?? uniParamsManager.getParam("aid")
so if a config object exists, its aid *overrides* the desktop one. That is the
one field we have not checked, and every SMS route says 16 该应用无权限 — an
application-identity rejection.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(r"F:\Doubao_sandbox\recon\bizpak")
hits = 0
for f in sorted(ROOT.glob("*.js")):
    try:
        text = f.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        continue
    if "passinSDKConfig" not in text:
        continue
    for m in re.finditer(r"passinSDKConfig", text):
        seg = re.sub(r"\s+", " ", text[max(0, m.start() - 300): m.start() + 300])
        # only show places that *assign* it or pass it in
        if "aid" in seg or "={" in seg or ":" in seg[max(0, len(seg) // 2 - 60):]:
            print("\n=== %s @%d ===" % (f.name, m.start()))
            print(seg[:600])
            hits += 1
            if hits >= 8:
                raise SystemExit(0)
print("\nassignment contexts:", hits)
