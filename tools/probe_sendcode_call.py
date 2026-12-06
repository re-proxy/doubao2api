"""What does the caller pass INTO sendCode?

`passportApi.sendCode(i)` in the login dialog takes one argument. The login page
builds it. Look at the call site and the component state feeding it — that may
carry the extra fields (`type`, `extra_params`, `service`, `scene`).

    python tools/probe_sendcode_call.py
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(r"F:\Doubao_sandbox\recon\bizpak")

# the call sites we saw were in e00095_97.js and e09771_10512.js
for name in ("e00095_97.js", "e09771_10512.js"):
    f = ROOT / name
    if not f.exists():
        continue
    text = f.read_text(encoding="utf-8", errors="ignore")
    print("\n===== %s =====" % name)
    for m in list(re.finditer(r"passportApi\.sendCode", text))[:2]:
        seg = re.sub(r"\s+", " ", text[max(0, m.start() - 900): m.start() + 300])
        print("\n@%d %s" % (m.start(), seg[-1000:]))

    # and how the input value `i` is produced
    for m in list(re.finditer(r"handleFirstInput|setAccount|mobileInput|onChange", text))[:3]:
        seg = re.sub(r"\s+", " ", text[max(0, m.start() - 200): m.start() + 320])
        print("\n  [input] %s" % seg[:420])
