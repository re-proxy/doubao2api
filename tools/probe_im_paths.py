"""Read the real /im/* paths out of the client bundle instead of guessing.

Each IM call is registered as
    (0, a.U)({url:"/im/...", cmd: ..., uplinkKey:"...", downlinkKey:"..."})
so the bundle is the authoritative source. Print every registration found.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(r"F:\Doubao_sandbox\recon\bizpak")
PATTERN = re.compile(
    r'url:"(/im/[a-z0-9_/\-]+)"\s*,\s*cmd:\s*([A-Za-z0-9_.]+|void 0)\s*'
    r'(?:,\s*uplinkKey:"([a-z0-9_]+)")?\s*(?:,\s*downlinkKey:"([a-z0-9_]+)")?')

found: dict[str, tuple[str, str, str]] = {}
for f in sorted(ROOT.glob("*.js")):
    try:
        text = f.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        continue
    for m in PATTERN.finditer(text):
        found.setdefault(m.group(1), (m.group(2), m.group(3) or "", m.group(4) or ""))

print("distinct /im paths: %d" % len(found))
for path in sorted(found):
    cmd, up, down = found[path]
    print("  %-42s cmd=%-28s up=%s" % (path, cmd, up))
