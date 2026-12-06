"""Print the full passport endpoint table (the `oO` / `P0` objects).

The table is a plain object literal mapping names to paths. Extract every
`NAME:"/passport/..."` pair in the module that defines them.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(r"F:\Doubao_sandbox\recon\bizpak")
PAIR = re.compile(r"([A-Z][A-Z0-9_]{4,40})\s*:\s*([\"'])(/[a-z0-9_/\-.]{4,90})\2")

best: dict[str, str] = {}
best_file = ""
for f in sorted(ROOT.glob("*.js")):
    try:
        text = f.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        continue
    found = {}
    for m in PAIR.finditer(text):
        found[m.group(1)] = m.group(3)
    if len(found) > len(best):
        best, best_file = found, f.name

print("endpoint table: %s  (%d entries)" % (best_file, len(best)))
for name in sorted(best):
    print("  %-34s %s" % (name, best[name]))
