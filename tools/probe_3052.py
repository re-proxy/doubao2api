"""What does error_code 3052 mean, and what does the passport form require?

3052 with description "error" is a bare validation failure. Two things to check:
  * whether 3052 appears in the bundle's own error tables (the client maps codes
    to user-facing text, so the table names the field)
  * what `findSendCodeError` / equivalent treats as the real payload keys

Also worth noting: the transport signs requests when an appKey is configured
(`vl()` builds `sign=sha256(sortedParams & app_key=...)` plus a `qs` field). If
signing is mandatory for this endpoint, an unsigned request would fail validation
with exactly this kind of bare error.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(r"F:\Doubao_sandbox\recon\bizpak")

print("=== 3052 mentions ===")
for f in sorted(ROOT.glob("*.js")):
    try:
        text = f.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        continue
    for m in list(re.finditer(r"\b3052\b", text))[:2]:
        seg = re.sub(r"\s+", " ", text[max(0, m.start() - 300): m.start() + 300])
        print("\n%s @%d\n  %s" % (f.name, m.start(), seg[:560]))

print("\n\n=== sign / qs construction (vl) ===")
for f in sorted(ROOT.glob("*.js")):
    try:
        text = f.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        continue
    if "app_key=" not in text:
        continue
    for m in list(re.finditer(r"app_key=", text))[:1]:
        seg = re.sub(r"\s+", " ", text[max(0, m.start() - 700): m.start() + 400])
        print("\n%s @%d\n  %s" % (f.name, m.start(), seg[:1000]))
