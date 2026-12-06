"""The real encryptParams wraps payloads as `json_str` and encrypts them.

Evidence (e00128_130.js @43754):
    let { encryptParams: t } = await W();
    r = t({ json_str: JSON.stringify({ email }) }, ["json_str"])?.json_str

So the contract is:
    encryptParams({json_str: "..."}, keepList) -> { json_str: "<cipher>" }

`keepList` names the fields kept in the clear. That means every passport body we
sent is *unencrypted* and therefore incomplete — which is exactly `4 参数错误`.

Find the implementation: search for the function that produces `json_str`
(module loaded by W) and see which algorithm/host it needs.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(r"F:\Doubao_sandbox\recon\bizpak")
NEEDLES = ["json_str", "encryptParams", "secsdk", "jsEncrypt", "sm2", "sm4", "AES"]

hits = 0
for f in sorted(ROOT.glob("*.js")):
    try:
        text = f.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        continue
    if "json_str" not in text:
        continue
    for m in list(re.finditer(r"json_str", text))[:2]:
        seg = re.sub(r"\s+", " ", text[max(0, m.start() - 300): m.start() + 400])
        # only show ones that look like encryption plumbing
        if any(k in seg for k in ("encrypt", "decrypt", "cipher", "publicKey", "b64")):
            print("\n=== %s @%d ===" % (f.name, m.start()))
            print(seg[:680])
            hits += 1
            if hits >= 6:
                raise SystemExit(0)
print("\nhits:", hits)
