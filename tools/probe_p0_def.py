"""Print the actual `P0` (a) and `oO` (u) objects.

The export line is:
    {P0: a, PL: h, oO: u, x8: {MOBILE_CODE_URL:"/send_activation_code/", ...}}
so `sendCode` calls `a.SEND_MOBILE_CODE` while the fallback helper calls
`u.SEND_MOBILE_CODE`. Print both object literals; they are the ground truth for
which path the desktop login really hits.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

SRC = Path(r"F:\Doubao_sandbox\recon\bizpak\e00092_94.js")
text = SRC.read_text(encoding="utf-8", errors="ignore")

# variables assigned just before the export line
export_at = text.find("P0:a")
if export_at < 0:
    export_at = text.find("P0: a")
head = text[max(0, export_at - 4000): export_at]
print("=== 4000 chars before the export line ===")
print(re.sub(r"\s+", " ", head)[-3800:])
