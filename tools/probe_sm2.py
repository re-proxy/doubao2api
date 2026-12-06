"""How does the passport encrypt its body?

`setPublicKey` (100), `SM2`/`sm2` (43+33) and `JSEncrypt` (4) all appear, and the
real encryptParams produces `{json_str: "<cipher>"}`. SM2 with a server-provided
public key is the likely mechanism — which would mean the request body is
encrypted against a key the *server hands out* at runtime.

Find:
  * where setPublicKey is called and with what key source
  * the SM2 encrypt call used for json_str

    python tools/probe_sm2.py
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(r"F:\Doubao_sandbox\recon\bizpak")
shown = 0

for f in sorted(ROOT.glob("*.js")):
    try:
        text = f.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        continue
    for pat in (r"setPublicKey", r"json_str\s*:\s*[a-zA-Z_$]+\(", r"doEncrypt",
                r"sm2\.doEncrypt", r"getPublicKey"):
        for m in list(re.finditer(pat, text))[:1]:
            seg = re.sub(r"\s+", " ", text[max(0, m.start() - 260): m.start() + 340])
            keyish = any(k in seg for k in ("key", "Key", "json_str", "encrypt"))
            if not keyish:
                continue
            print("\n=== %s | %s @%d ===" % (f.name, pat[:18], m.start()))
            print(seg[:600])
            shown += 1
            if shown >= 10:
                raise SystemExit(0)
print("\nshown:", shown)
