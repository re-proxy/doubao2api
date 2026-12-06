"""The real `encryptParams` — not the identity default.

In e00128_130.js the base class has:
    this.encryptParams = (e, t) => e;          // default, identity
but createPassportSDK() then does:
    let { WebInterfaceSdk: t, encryptParams: r } = await W();
    ...
    this.encryptParams = r;                    // REPLACED by the real one

So the default told us nothing. The real encryptParams comes from module `W()`
(GAC profile / passport SDK loader). Find it: it likely attaches a signature
(like `_signature` or `x-tt-*`) or encrypts the body, which would explain
4 参数错误 from a body that looks complete.

    python tools/probe_real_encrypt.py
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(r"F:\Doubao_sandbox\recon\bizpak")

# Locate the async function W in e00128_130.js that yields WebInterfaceSdk+encryptParams
src = ROOT / "e00128_130.js"
text = src.read_text(encoding="utf-8", errors="ignore")

m = re.search(r"(\w+)\s*=\s*async\s*\(\)\s*=>\s*\{[^}]{0,400}WebInterfaceSdk", text)
if not m:
    m = re.search(r"async function (\w+)\s*\([^)]*\)\s*\{[^}]{0,400}WebInterfaceSdk", text)
print("loader match:", bool(m))
if m:
    start = m.start()
    print(re.sub(r"\s+", " ", text[start:start + 1400])[:1300])

# find where encryptParams property is produced next to WebInterfaceSdk
for hit in list(re.finditer(r"encryptParams", text))[:10]:
    seg = re.sub(r"\s+", " ", text[max(0, hit.start() - 260): hit.start() + 320])
    if "WebInterfaceSdk" in seg or "=>" in seg or "function" in seg:
        print("\n@%d  %s" % (hit.start(), seg[:560]))
