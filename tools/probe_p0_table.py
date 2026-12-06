"""Resolve P0.SEND_MOBILE_CODE / P0.SMS_LOGIN to their real paths.

There are two tables: `oO` (used by the "not logged in" helpers) and `P0` (used
by `sendCode` / `smsLogin`, which is what the desktop login dialog calls with
type 7). We resolved `oO` earlier; now resolve `P0`, which may differ.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(r"F:\Doubao_sandbox\recon\bizpak")

# find the module that defines both SEND_MOBILE_CODE and SMS_LOGIN as paths
PAIR = r"([A-Z][A-Z0-9_]{3,34})\s*:\s*([\"'])(/[a-z0-9_/\-.]{3,80})\2"

best: dict[str, str] = {}
best_file = ""
for f in sorted(ROOT.glob("*.js")):
    try:
        text = f.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        continue
    if "SEND_MOBILE_CODE" not in text or "SMS_LOGIN" not in text:
        continue
    found = {m.group(1): m.group(3) for m in re.finditer(PAIR, text)}
    if "SEND_MOBILE_CODE" in found and "SMS_LOGIN" in found:
        if len(found) > len(best):
            best, best_file = found, f.name

if not best:
    print("no table with both keys; dumping every SEND_MOBILE_CODE context")
    for f in sorted(ROOT.glob("*.js")):
        try:
            text = f.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        for m in list(re.finditer("SEND_MOBILE_CODE", text))[:2]:
            seg = re.sub(r"\s+", " ", text[max(0, m.start() - 200): m.start() + 240])
            print("\n%s @%d: %s" % (f.name, m.start(), seg[:420]))
    raise SystemExit(0)

print("table: %s (%d entries)" % (best_file, len(best)))
for key in ("SEND_MOBILE_CODE", "SMS_LOGIN", "CHECK_MOBILE_CODE", "CHECK_LOGIN",
            "MOBILE_CODE_URL", "MOBILE_CODE_LOGIN_URL"):
    if key in best:
        print("  %-24s %s" % (key, best[key]))
print("\nall keys:")
for k in sorted(best):
    print("  %-28s %s" % (k, best[k]))
