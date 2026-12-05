"""What goes into loadRequestMeta(): baseURL, params, headers for the SSE call.

The client does not build the /chat/completion URL itself. It asks
`sseRequestContextService.getRequestMeta({messages})` and applies whatever comes
back. That service is where client-only identity can live — exactly the part we
have never reproduced, and the likely reason our requests get throttled.

Searches the bundle for the service implementation and prints its context.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(r"F:\Doubao_sandbox\recon\bizpak")
NEEDLES = [
    "getRequestMeta",
    "sseRequestContextService",
    "SseRequestContext",
    "request_meta",
]


def main() -> int:
    files = sorted(ROOT.glob("*.js"))
    print("scanning %d files for %d needles" % (len(files), len(NEEDLES)))
    hits = 0
    for f in files:
        try:
            text = f.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        for needle in NEEDLES:
            i = text.find(needle)
            if i < 0:
                continue
            hits += 1
            seg = re.sub(r"\s+", " ", text[max(0, i - 260): i + 900])
            print("\n=== %s  (%s @ %d) ===" % (f.name, needle, i))
            print(seg[:1100])
            if hits >= 6:
                print("\n(stopping after %d hits)" % hits)
                return 0
    if not hits:
        print("no occurrences found")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
