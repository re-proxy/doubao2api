"""What does the form POST to /passport/... actually carry?

e06377_7118.js showed form encoding with {server_data, need_session_dtrait}. Now that
we use a form body the server answers 3052 instead of 1003 -- a different layer,
i.e. it got further. 3052 in this API family is a missing-field error.

Print the full request code from that module (headers, body keys, and the endpoint),
plus any other form-building call sites.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(r"F:\Doubao_sandbox\recon\bizpak")

f = ROOT / "e06377_7118.js"
text = f.read_text(encoding="utf-8", errors="ignore")
print("=== e06377_7118.js around the form request ===")
i = text.find("x-www-form-urlencoded")
seg = re.sub(r"\s+", " ", text[max(0, i - 2200): i + 1200])
print(seg)

print("\n\n=== every urlencoded call site ===")
count = 0
for src in sorted(ROOT.glob("*.js")):
    try:
        t = src.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        continue
    for m in list(re.finditer(r"x-www-form-urlencoded", t))[:1]:
        body = re.sub(r"\s+", " ", t[max(0, m.start() - 700): m.start() + 700])
        # only show ones that look like passport
        if "passport" in body.lower():
            print("\n--- %s @%d ---\n%s" % (src.name, m.start(), body[:1100]))
            count += 1
            if count >= 3:
                raise SystemExit(0)
