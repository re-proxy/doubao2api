"""Read the desktop passport construction in full.

e00091_93.js builds `passportSDKConfig` with:
    host, captchaOptions.fp = verify_<device_id>, requestInterceptors
and getGeneralSDKParams() returns {did, device_id, iid}.

That `did` / `iid` pair is the piece we never sent, and the SDK likely derives its
application identity from it. Print the whole block.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

SRC = Path(r"F:\Doubao_sandbox\recon\bizpak\e00091_93.js")
text = SRC.read_text(encoding="utf-8", errors="ignore")
print("bytes:", len(text))

start = text.find("passportSDKConfig:")
if start < 0:
    print("not found")
    raise SystemExit(1)
seg = text[start - 600: start + 3000]
seg = re.sub(r"\s+", " ", seg)
print(seg[:3400])
