"""Find the passport endpoint table the client's SDK actually uses.

The client wraps passport in `WebInterfaceSdk`, whose `notLoginSendCode` /
`notLoginValidateMobile` post `{mobile, type: 34}` to SEND_MOBILE_CODE /
CHECK_MOBILE_CODE after `encryptParams(...)`. That type (34) differs from the
27 we used, and 34 is the login path rather than registration.

This prints those constants and the encryptParams helper.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(r"F:\Doubao_sandbox\recon\bizpak")
NEEDLES = ["SEND_MOBILE_CODE", "CHECK_MOBILE_CODE", "encryptParams", "MOBILE_LOGIN"]

seen: set[str] = set()
for f in sorted(ROOT.glob("*.js")):
    try:
        text = f.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        continue
    for needle in NEEDLES:
        for m in list(re.finditer(re.escape(needle), text))[:2]:
            seg = text[max(0, m.start() - 260): m.start() + 320]
            seg = re.sub(r"\s+", " ", seg)
            key = seg[:120]
            if key in seen:
                continue
            seen.add(key)
            print("\n=== %s | %s @%d ===" % (f.name, needle, m.start()))
            print(seg[:560])
            if len(seen) >= 12:
                raise SystemExit(0)
print("\nunique contexts:", len(seen))
