"""Resolve the template variables `o` and `i` that build the P0 paths.

P0 is built as `${o}/mobile/send_code/` and oO as `${i}/send_code/`, so the real
URL depends entirely on those two constants. They are defined just above the
object literals — find them.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

SRC = Path(r"F:\Doubao_sandbox\recon\bizpak\e00092_94.js")
text = SRC.read_text(encoding="utf-8", errors="ignore")

anchor = text.find("/mobile/send_code/")
head = text[max(0, anchor - 3000): anchor]

print("=== looking for o=/i= definitions before the table ===")
for name in ("o", "i", "n"):
    for m in re.finditer(r"\b%s\s*=\s*([^,;}]{1,80})" % name, head):
        val = m.group(1).strip()
        if any(k in val for k in ("passport", "/", '"', "'", "`")):
            print("  %s = %s" % (name, val[:90]))

print("\n=== raw tail of the module before the table ===")
print(re.sub(r"\s+", " ", head)[-1500:])
