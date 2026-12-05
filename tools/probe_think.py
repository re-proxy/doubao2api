"""Dump the raw stream of a think-mode request to find the reasoning channel.

Anonymous mode only ever produced 2001/2001; with a logged-in session we now see
2001/10000 plus 2010 and 2011. This prints every frame's type/content_type and
the raw `message` JSON so we can see where the chain of thought actually lives.

    python tools/probe_think.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

from doubao_client import params, protocol  # noqa: E402
from doubao_client.client import DoubaoClient  # noqa: E402
from doubao_client.session import Session  # noqa: E402

PROMPT = "9.11 和 9.9 哪个大？请先仔细思考再回答。"
MODE = int(sys.argv[1]) if len(sys.argv) > 1 else 1


def main() -> int:
    cli = DoubaoClient(Session.load())
    body = protocol.chat_body(PROMPT, need_deep_think=MODE)
    raw = json.dumps(body, ensure_ascii=False)
    url, headers = cli._signed(params.CHAT_PATH, raw)
    resp = cli.http.post(url, data=raw.encode(), headers=headers, timeout=120, stream=True)

    seen = {}
    text = think = ""
    n = 0
    for frame in protocol.iter_sse_frames(
            (ln.decode("utf-8", "replace") for ln in resp.iter_lines())):
        ev = protocol.decode_event(frame)
        n += 1
        key = "%s/%s" % (ev.event_type, ev.content_type)
        seen[key] = seen.get(key, 0) + 1
        msg = (ev.payload or {}).get("message") or {}
        content = msg.get("content")
        # show the first sample of each distinct (event_type, content_type)
        if seen[key] <= 1:
            print("\n=== %s  (keys=%s)" % (key, sorted(msg)[:8]))
            print("    content:", str(content)[:300])
            other = {k: v for k, v in msg.items() if k not in ("content",)}
            if other:
                print("    other  :", json.dumps(other, ensure_ascii=False)[:300])
        if isinstance(content, str):
            try:
                d = json.loads(content)
            except Exception:
                d = {}
            if isinstance(d, dict):
                for k in ("text", "think", "thinking", "reasoning_content"):
                    if isinstance(d.get(k), str):
                        if k == "text":
                            text += d[k]
                        else:
                            think += d[k]
        if ev.is_final:
            break
    resp.close()

    print("\n--- totals ---")
    print("frames :", n)
    print("types  :", json.dumps(seen, ensure_ascii=False))
    print("text   :", text[:300].replace("\n", " "))
    print("think  :", think[:400].replace("\n", " ") or "(empty)")
    cli.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
