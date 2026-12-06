"""Which SMS method does the DESKTOP UI actually call?

The desktop app gets its passport object from `getFlowAccount().passportApi`.
Find the call sites for the SMS methods on that object:
    sendCode / sendCodeInApp / openSendCode / validateCode / validateCodeInApp
and see which ones the desktop page invokes, plus the params it passes.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(r"F:\Doubao_sandbox\recon\bizpak")
METHODS = ["openSendCode", "authTicketSms", "sendCodeInApp", "validateCodeInApp",
           "passportApi.sendCode", "passportApi.validateCode"]

for f in sorted(ROOT.glob("*.js")):
    try:
        text = f.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        continue
    for name in METHODS:
        for m in list(re.finditer(re.escape(name), text))[:1]:
            seg = re.sub(r"\s+", " ", text[max(0, m.start() - 320): m.start() + 420])
            print("\n=== %s | %s @%d ===" % (f.name, name, m.start()))
            print(seg[:760])
