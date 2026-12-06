"""Locate MB (the encryptParams implementation) precisely.

The export table says `yMF:()=>MB`. The definition may be a const arrow function
assigned anywhere in the module, or imported from another chunk. Search every
form and print the closest match with context.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

SRC = Path(r"F:\Doubao_sandbox\recon\bizpak\e00175_177.js")
text = SRC.read_text(encoding="utf-8", errors="ignore")
print("bytes:", len(text))

forms = [
    r"\bMB\s*=\s*\(",
    r"\bMB\s*=\s*function",
    r"const\s+MB\b",
    r"let\s+MB\b",
    r"var\s+MB\b",
    r"\bMB\b\s*=\s*[A-Za-z_$]",
]
for pat in forms:
    for m in list(re.finditer(pat, text))[:3]:
        print("\n=== %s @%d ===" % (pat, m.start()))
        print(re.sub(r"\s+", " ", text[max(0, m.start() - 100): m.start() + 480])[:560])

# count references
print("\nMB occurrences:", len(re.findall(r"\bMB\b", text)))
