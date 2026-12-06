"""What headers does the passport SDK actually send?

I have been posting a browser-ish header set copied from an unrelated `/im/*`
request. The passport SDK builds its own, and the server may reject a mismatched
combination before it even looks at the number — which would look like a phone
error.

`requestInterceptors` in the desktop config only adds
`x-tt-passport-csrf-token`, so the rest comes from the SDK's own transport layer.
Find that transport: it should add `X-Requested-With`-style markers, an sdk
version, or a device fingerprint.

    python tools/probe_passport_headers.py
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(r"F:\Doubao_sandbox\recon\bizpak")

TARGETS = [
    r"x-tt-passport",
    r"X-Tt-Passport",
    r"x-requested-with",
    r"passport-sdk",
    r"sdk-version",
    r"x-tt-appid",
    r"x-tt-device",
    r"x-tt-token",
]

for f in sorted(ROOT.glob("*.js")):
    try:
        text = f.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        continue
    if "passport" not in text.lower():
        continue
    for pat in TARGETS:
        for m in list(re.finditer(pat, text, re.I))[:1]:
            seg = re.sub(r"\s+", " ", text[max(0, m.start() - 240): m.start() + 300])
            print("\n=== %s | %s @%d ===" % (f.name, pat, m.start()))
            print(seg[:540])
