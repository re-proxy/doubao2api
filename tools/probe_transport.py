"""Where does the client actually send a chat message?

Two candidate transports were found in the bundle:
  * `/chat/completion`      - used by im-sdk (what we implemented)
  * `/im/*` packet commands - the generic IM transport (PUT_MESSAGE etc.)

This prints the module context around each `/chat/completion` occurrence and the
im-gateway helper it goes through, so the layering is explicit rather than assumed.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

SRC = Path(r"F:\Doubao_sandbox\recon\bizpak\e02730_2735.js")
text = SRC.read_text(encoding="utf-8", errors="replace")
print("bundle:", SRC.name, len(text), "bytes")

# 1. module ids that define the im-gateway / request factory
for marker in ("im-sdk/api/src/utils/im-gateway.ts",
               "im-sdk/api/src/utils/request-factory.ts",
               "im-sdk/protocol/src/transform/uplink.ts"):
    i = text.find(marker)
    print("\n=== %s @ %s ===" % (marker, i))
    if i < 0:
        continue
    seg = text[i:i + 700]
    print(seg[:700])

# 2. every /chat/completion call site with its surroundings
print("\n=== /chat/completion call sites ===")
for m in re.finditer(r'/chat/completion', text):
    seg = text[max(0, m.start() - 320): m.start() + 120]
    seg = re.sub(r"\s+", " ", seg)
    print("  @%d … %s" % (m.start(), seg[-380:]))
