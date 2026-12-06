"""What does encryptParams() actually do?

The client wraps every passport form body in `encryptParams(payload, keepList)`.
If it merely JSON-encodes or adds a signature, we can reproduce it; if it
encrypts, the login endpoints may require it.

Looks for the `MF` export of module "lO" (that is what encryptParams maps to).
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(r"F:\Doubao_sandbox\recon\bizpak")

# find the module that defines MF alongside Ri/g3/k0 (the "lO" module surface)
CANDIDATES = ["MF:", "MF=", "g3:", "k0:", "Ri:"]
for f in sorted(ROOT.glob("*.js")):
    try:
        text = f.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        continue
    if text.count("MF:") + text.count("g3:") < 2:
        continue
    for m in re.finditer(r"MF:\s*(?:\(\)\s*=>\s*)?([A-Za-z_$][\w$]*)", text):
        name = m.group(1)
        seg = re.sub(r"\s+", " ", text[max(0, m.start() - 200): m.start() + 200])
        print("\n=== %s: MF -> %s ===" % (f.name, name))
        print(seg[:400])
        # definition of that function
        for d in re.finditer(r"(?:function|let|var)\s+%s\s*[=\(]" % re.escape(name), text):
            body = re.sub(r"\s+", " ", text[d.start(): d.start() + 900])
            print("\n  --- def ---")
            print("  " + body[:880])
            break
        raise SystemExit(0)
print("not found")
