"""Which protoVersion does the client negotiate, and what does it change?

`e06680_7421.js` shows the SSE client takes a `protoVersion` and, when the
sent event has `ext.useSamanthaChat`, prepends "/samantha" to the path. That means
there are (at least) two protocol versions over the same endpoint family, and the
client picks one at runtime. If we always speak the old one, we may be the odd
one out — and that is a plausible reason for being treated as a bot.

Prints every protoVersion reference and the surrounding decision logic.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(r"F:\Doubao_sandbox\recon\bizpak")
NAMES = ("protoVersion", "proto_version", "useSamanthaChat", "samanthaChatProtocol")

seen = 0
done = False
for f in sorted(ROOT.glob("*.js")):
    if done:
        break
    try:
        text = f.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        continue
    for name in NAMES:
        if done:
            break
        for m in list(re.finditer(re.escape(name), text))[:2]:
            seen += 1
            seg = re.sub(r"\s+", " ", text[max(0, m.start() - 200): m.start() + 420])
            print("\n=== %s | %s @%d ===" % (f.name, name, m.start()))
            print(seg[:680])
            if seen >= 10:
                print("\n(stopped after %d hits)" % seen)
                done = True
                break
if not done:
    print("\ntotal hits:", seen)
