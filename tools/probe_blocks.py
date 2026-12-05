"""Recover the block-level stream protocol (proto v2) from the client bundle.

Findings so far:
  * two generations live side by side: ``/samantha/chat/completion`` (sentEvent +
    completion_option) and ``/chat/completion`` (client_meta + messages);
  * the client negotiates ``proto_version`` at runtime (VERSION event, then
    `updateSamanthaChatTaskProtoVersion`) and switches the message pipe;
  * streamed pieces are BLOCKLIST events whose blocks look like
    {is_delta, id, content_type, content_obj, meta_infos, parent_id, pid, reset_block}.

This prints the BLOCKLIST handler and the block/pipe plumbing around it.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

SRC = Path(r"F:\Doubao_sandbox\recon\bizpak\e06680_7421.js")
text = SRC.read_text(encoding="utf-8", errors="ignore")
print("bundle:", SRC.name, len(text), "bytes")

NEEDLES = [
    "BLOCKLIST",
    "content_obj",
    "reset_block",
    "meta_infos",
    "VERSION_NORAML",
    "pipe_manager",
]

for needle in NEEDLES:
    positions = [m.start() for m in re.finditer(re.escape(needle), text)][:2]
    for pos in positions:
        seg = re.sub(r"\s+", " ", text[max(0, pos - 300): pos + 700])
        print("\n=== %s @%d ===" % (needle, pos))
        print(seg[:900])
