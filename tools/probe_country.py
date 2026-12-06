"""How does the client's phone input model countries?

From the login component we saw:
    <CountryCodeSelect defaultRegionCode={...} onlyCNCode={...}
                       phoneNumberGroups={...} onChange={...} />
and the passport error context does `country_code: e.split(" ")?.[0]`, so the
posted value is "<country> <number>".

Find:
  * where the country list comes from (static table? server call?)
  * what `onlyCNCode` gates
  * the remembered-selection key (it read `R.d8.getItem(n9)`)

    python tools/probe_country.py
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(r"F:\Doubao_sandbox\recon\bizpak")

# 1. the country-code table: look for entries with phone_code and a name
print("=== modules defining phone_code tables ===")
count = 0
for f in sorted(ROOT.glob("*.js")):
    try:
        text = f.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        continue
    if "phone_code" not in text:
        continue
    m = re.search(r"phone_code", text)
    seg = re.sub(r"\s+", " ", text[max(0, m.start() - 380): m.start() + 420])
    print("\n%s @%d\n  %s" % (f.name, m.start(), seg[:760]))
    count += 1
    if count >= 4:
        break

# 2. onlyCNCode gating
print("\n=== onlyCNCode usage ===")
for f in sorted(ROOT.glob("*.js")):
    try:
        text = f.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        continue
    for m in list(re.finditer(r"onlyCNCode", text))[:1]:
        seg = re.sub(r"\s+", " ", text[max(0, m.start() - 420): m.start() + 480])
        print("\n%s @%d\n  %s" % (f.name, m.start(), seg[:860]))
