"""Find where `o` and `i` are bound in the passport module.

They are used as `${o}/mobile/...` and `${i}/send_code/...`. The module is a
webpack factory: `function(e,t,r){...}` with `let o=..., i=..., n=...` near the
top. Print the first 1200 chars of that factory.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

SRC = Path(r"F:\Doubao_sandbox\recon\bizpak\e00092_94.js")
text = SRC.read_text(encoding="utf-8", errors="ignore")

anchor = text.find("/mobile/send_code/")
# walk back to the start of this webpack module descriptor
seg = text[max(0, anchor - 9000): anchor]

# show candidate bindings for o / i / n with a string-ish right-hand side
print("=== candidate bindings (whole module window) ===")
for m in re.finditer(r"[,;{]\s*(o|i|n)\s*=\s*([^,;}\)]{1,120})", seg):
    val = m.group(2).strip()
    print("  %s = %s" % (m.group(1), val[:110]))

print("\n=== first 900 chars of the module ===")
start = seg.find("function(e,t,r)")
if start < 0:
    start = seg.find("(e,t,r)")
print(re.sub(r"\s+", " ", seg[max(0, start): max(0, start) + 900]))
