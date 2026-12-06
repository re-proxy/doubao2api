"""What does `MF(payload, list)` do to the body?

`sendCode` builds:
    n = MF({mobile, type:7, ...extra}, ["mobile","type"])
so the second argument looks like a field filter. If MF *drops* those keys, the
wire body has no mobile at all — which would explain 4 参数错误 even though we do
send `mobile`.

MF is exported from the "lO" module. Locate it precisely and print the body.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(r"F:\Doubao_sandbox\recon\bizpak")

# MF is a named export; find `MF:()=>NAME` then NAME's definition in the same file
for f in sorted(ROOT.glob("*.js")):
    try:
        text = f.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        continue
    m = re.search(r"MF:\s*(?:\(\)\s*=>\s*)?([A-Za-z_$][\w$]*)", text)
    if not m:
        continue
    name = m.group(1)
    print("file: %s   MF -> %s" % (f.name, name))
    # definition forms: `function NAME(`, `NAME=(`, `let NAME=`, `NAME:function`
    for pat in (rf"function\s+{re.escape(name)}\s*\(",
                rf"\b{re.escape(name)}\s*=\s*(?:function|\()",
                rf"\b{re.escape(name)}\s*:\s*function"):
        d = re.search(pat, text)
        if d:
            body = re.sub(r"\s+", " ", text[d.start(): d.start() + 1100])
            print("\n--- def ---\n" + body[:1000])
            break
    else:
        # maybe it delegates to another module symbol
        print("  (no local definition; showing export context)")
        print(re.sub(r"\s+", " ", text[max(0, m.start() - 300): m.start() + 200])[:500])
    break
