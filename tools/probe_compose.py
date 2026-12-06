"""How does the login UI compose the string it hands to sendCode?

The component takes `defaultRegionCode`, `onNextClick`, `onMobileChange`,
`onFirstInput`. `sendCode(i)` receives that composed value, and the passport error
context does `country_code: e.split(" ")?.[0]` — implying a space is present.

Find the composition so we send exactly the same string instead of guessing
between "13800138000", "+86 13800138000" and "8613800138000".
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(r"F:\Doubao_sandbox\recon\bizpak")

PATTERNS = [
    r"onNextClick", r"onMobileChange", r"defaultRegionCode",
    r"regionCode\s*\+", r"\+\$\{?[a-zA-Z_$]+",
]

seen = 0
for name in ("e00095_97.js", "e09771_10512.js"):
    f = ROOT / name
    if not f.exists():
        continue
    text = f.read_text(encoding="utf-8", errors="ignore")
    print("\n########## %s ##########" % name)
    for pat in PATTERNS:
        for m in list(re.finditer(pat, text))[:2]:
            seg = re.sub(r"\s+", " ", text[max(0, m.start() - 300): m.start() + 380])
            print("\n--- %s @%d ---\n%s" % (pat, m.start(), seg[:620]))
            seen += 1
            if seen >= 8:
                raise SystemExit(0)
