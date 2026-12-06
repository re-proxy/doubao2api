"""What is `passportApi.sendCode`? Follow it to the endpoint and type.

The desktop login dialog calls `getFlowAccount().passportApi.sendCode(mobile)`.
`sendCode` lives on the passport SDK object, so its shape is defined by the SDK's
plugin layer. Find `sendCode` definitions and their default `type`.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(r"F:\Doubao_sandbox\recon\bizpak")
PATTERNS = [
    r'sendCode\s*[:=]\s*(?:async\s*)?\(?[a-zA-Z_$]*\)?\s*=>',
    r'sendCode\s*[:=]\s*function',
    r'"sendCode"',
    r"sendCode\(e,t\)",
]

shown = 0
for f in sorted(ROOT.glob("*.js")):
    try:
        text = f.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        continue
    for pat in PATTERNS:
        for m in list(re.finditer(pat, text))[:1]:
            seg = re.sub(r"\s+", " ", text[max(0, m.start() - 350): m.start() + 550])
            print("\n=== %s | %s @%d ===" % (f.name, pat[:24], m.start()))
            print(seg[:820])
            shown += 1
            if shown >= 8:
                raise SystemExit(0)
print("\nshown:", shown)
