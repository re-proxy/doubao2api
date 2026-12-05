"""Ask the server for block mode (proto_version=2) and see what comes back.

The client negotiates the stream generation at runtime, so the server may accept a
request to use it from the start. If it does, reasoning should appear as a
separate content_type instead of being absent.

    python tools/probe_v2.py [--no-hint]
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

from doubao_client import block_protocol as bp  # noqa: E402
from doubao_client.client import DoubaoClient, DoubaoError  # noqa: E402
from doubao_client.session import Session  # noqa: E402

PROMPT = "9.11 和 9.9 哪个大？请一步一步分析。"


def main() -> int:
    cli = DoubaoClient(Session.load())
    cli.bootstrap()
    for version in (2, 0):
        print("\n=== proto_version=%d ===" % version)
        frames = 0
        text = think = ""
        types: dict[int, int] = {}
        conv = ""
        try:
            for delta in cli.chat_stream(PROMPT, need_deep_think=1,
                                         proto_version=version):
                frames += 1
                if getattr(delta, "conversation_id", ""):
                    conv = delta.conversation_id
                for t in getattr(delta, "block_types", []) or []:
                    types[t] = types.get(t, 0) + 1
                text += getattr(delta, "text", "") or ""
                think += getattr(delta, "think", "") or ""
                if delta.kind == "version":
                    print("  VERSION event -> proto_version=%s" % delta.proto_version)
                if frames >= 60 and delta.kind != "finish":
                    break
                if delta.kind == "finish":
                    break
        except DoubaoError as e:
            print("  ERROR %s (%s) %s" % (e.kind, e.code, str(e)[:120]))
            time.sleep(15)
            continue
        print("  frames: %d | conv: %s | block_types: %s"
              % (frames, conv or "-", json.dumps(types)))
        print("  text : %s" % text[:120].replace("\n", " "))
        print("  think: %s" % (think[:160].replace("\n", " ") or "(empty)"))
        if think:
            print("\n>>> reasoning channel is populated with proto_version=%d" % version)
            cli.close()
            return 0
        time.sleep(20)
    cli.close()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
