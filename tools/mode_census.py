"""Census of event/content types per mode (quick/think/expert)."""
import collections
import json
import sys
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

from doubao_client.client import DoubaoClient, DoubaoError
from doubao_client.session import Session

prompt = sys.argv[1] if len(sys.argv) > 1 else "1+1=? 只回答数字"
modes = [int(x) for x in sys.argv[2].split(",")] if len(sys.argv) > 2 else [0, 1, 3]
names = {0: "quick", 1: "think", 3: "expert"}
cli = DoubaoClient(Session.load())
for i, mode in enumerate(modes):
    if i:
        time.sleep(8)  # upstream 710022002 is a burst guard
    name = names[mode]
    types = collections.Counter()
    keysets = []
    think = text = ""
    try:
        for ev in cli.chat_stream(prompt, need_deep_think=mode):
            types[(ev.event_type, ev.content_type)] += 1
            msg = ev.payload.get("message") or {}
            k = tuple(sorted(msg.keys()))[:6]
            if k and k not in keysets:
                keysets.append(k)
            think += ev.think
            text += ev.text
    except DoubaoError as e:
        print(name, "ERROR", e.kind, e.code, str(e)[:200])
        continue
    except Exception:
        traceback.print_exc()
        continue
    print("== %s ==" % name)
    print("  types :", dict(types))
    print("  keys  :", keysets[:3])
    print("  think :", think[:160].replace("\n", " "))
    print("  text  :", text[:160].replace("\n", " "))
cli.close()
