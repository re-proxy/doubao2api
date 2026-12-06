"""Where does the passport SDK put the payload: params or body?

The SDK's transport builds both `data` and `params` and merges the caller's keys
into one of them. `send_code` in the bundle is:

    this.request({url: P0.SEND_MOBILE_CODE, method:"POST", data: n})

so the caller says `data` — but the transport may move it to the query string when
the content-type is form-encoded. Read the transport's request builder to see
which one ends up on the wire.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(r"F:\Doubao_sandbox\recon\bizpak")
f = ROOT / "e06617_7358.js"
text = f.read_text(encoding="utf-8", errors="ignore")

# the transport function object is near the urlencoded header we found
i = text.find("x-www-form-urlencoded")
seg = text[max(0, i - 500): i + 3500]
seg = re.sub(r"\s+", " ", seg)
print(seg[:3800])

print("\n\n=== how params/data are serialised ===")
for pat in (r"paramsSerializer", r"qs\.stringify", r"objectToString",
            r"transformRequest", r"toFormData"):
    for m in list(re.finditer(pat, text))[:1]:
        ctx = re.sub(r"\s+", " ", text[max(0, m.start() - 260): m.start() + 420])
        print("\n--- %s @%d ---\n%s" % (pat, m.start(), ctx[:520]))
