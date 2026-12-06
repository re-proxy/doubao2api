"""Resolve the `P0` table itself (the one sendCode uses).

`sendCode` uses `o.P0.SEND_MOBILE_CODE` while the not-logged-in helpers use
`o.oO.SEND_MOBILE_CODE`. These are two distinct tables, so the path I tested may
belong to the wrong one. Locate the module export that defines P0/oO and print
the object literal.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

SRC = Path(r"F:\Doubao_sandbox\recon\bizpak\e00092_94.js")
text = SRC.read_text(encoding="utf-8", errors="ignore")
print("bytes:", len(text))

# module "sR" provides oO / P0; find its definition by the export names
for marker in ('P0:', 'oO:'):
    for m in list(re.finditer(re.escape(marker), text))[:3]:
        seg = re.sub(r"\s+", " ", text[max(0, m.start() - 120): m.start() + 300])
        print("\n=== %s @%d ===" % (marker, m.start()))
        print(seg[:420])

# Find object literals that contain SEND_MOBILE_CODE as a key with a path
print("\n=== path-valued SEND_MOBILE_CODE ===")
for m in re.finditer(r"SEND_MOBILE_CODE\s*:\s*([\"'])([^\"']+)\1", text):
    print("  ->", m.group(2))

print("\n=== any object with both keys ===")
for m in re.finditer(r"SMS_LOGIN\s*:\s*([\"'])([^\"']+)\1", text):
    print("  SMS_LOGIN ->", m.group(2))
