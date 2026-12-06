"""Resolve what encryptParams (module export MB) does, by locating its definition."""

from __future__ import annotations

import re
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

SRC = Path(r"F:\Doubao_sandbox\recon\bizpak\e00175_177.js")
text = SRC.read_text(encoding="utf-8", errors="ignore")
print("bundle bytes:", len(text))

# MB is referenced as an export; find any assignment/definition of it
for pat in (r"\bMB\s*=\s*", r"function\s+MB\b", r"\bMB\s*:\s*", r"let\s+MB\b", r"var\s+MB\b"):
    hits = [m.start() for m in re.finditer(pat, text)][:4]
    print("%-22s -> %s" % (pat, hits))

# dump each candidate with context
for m in list(re.finditer(r"\bMB\b", text))[:12]:
    seg = re.sub(r"\s+", " ", text[max(0, m.start() - 120): m.start() + 260])
    print("\n@%d  %s" % (m.start(), seg[:360]))
