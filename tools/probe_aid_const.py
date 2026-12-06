"""Find the aid the web passport app uses.

`x8` (the /send_activation_code/ group) answers 16 该应用无权限 with the desktop
aid 497858. The web SDK sends its own aid, which is a plain constant somewhere in
the bundle or in the page config.

Look for numbers that appear next to passport/aid in the bundle, and for any
"app_id"/"aid" default assignment.
"""

from __future__ import annotations

import re
import sys
from collections import Counter
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(r"F:\Doubao_sandbox\recon\bizpak")

# 1. direct assignments of aid/app_id in the account/passport area
print("=== aid assignments ===")
pat = re.compile(r'(?:aid|app_id|appId)\s*[:=]\s*["\']?(\d{3,10})')
hits: Counter[tuple[str, str]] = Counter()
where: dict[str, set[str]] = {}
for f in sorted(ROOT.glob("*.js")):
    try:
        text = f.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        continue
    if "passport" not in text.lower() and "account" not in text.lower():
        continue
    for m in pat.finditer(text):
        key = (m.group(1), f.name)
        hits[key] += 1
        where.setdefault(m.group(1), set()).add(f.name)

for (value, _fname), count in hits.most_common(20):
    print("  aid %-10s x%-3d  files=%d  %s"
          % (value, count, len(where[value]),
             ", ".join(sorted(where[value])[:3])))

# 2. the known values we already use, for contrast
print("\n=== context for the top candidates ===")
for value in [v for v, _ in hits.most_common(6)]:
    for f in sorted(ROOT.glob("*.js")):
        try:
            text = f.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        m = re.search(r'(?:aid|app_id|appId)\s*[:=]\s*["\']?' + value, text)
        if m:
            seg = re.sub(r"\s+", " ", text[max(0, m.start() - 180): m.start() + 160])
            print("\n  aid %s  (%s)\n    %s" % (value, f.name, seg[:320]))
            break
