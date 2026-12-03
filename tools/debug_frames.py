"""Dump raw frames from a live call so we can see the real shape."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

from doubao_client.client import DoubaoClient
from doubao_client.session import Session

cli = DoubaoClient(Session.load())
frames = []
try:
    for ev in cli.chat_stream(sys.argv[1] if len(sys.argv) > 1 else "用一句话介绍你自己"):
        frames.append({
            "event_type": ev.event_type,
            "content_type": ev.content_type,
            "text": ev.text,
            "think": ev.think,
            "conv": ev.conversation_id,
            "payload": ev.payload,
        })
        if len(frames) >= 25:
            break
finally:
    cli.close()

for f in frames:
    print(json.dumps(f, ensure_ascii=False)[:700])
print("\nTOTAL", len(frames))
