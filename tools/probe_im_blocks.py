"""Probe content_block shapes against /chat/completion until one is accepted.

710020202 "common invalid param" comes back before any model work, so trying a
handful of shapes costs nothing but a round trip each.
"""

from __future__ import annotations

import json
import sys
import time
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

from doubao_client import params, protocol  # noqa: E402
from doubao_client.client import DoubaoClient  # noqa: E402
from doubao_client.session import Session  # noqa: E402

TEXT = "9.11 和 9.9 哪个大？"
BOT_ID = "7338286299411103781"

VARIANTS = {
    "A block_type+content-json": {"block_type": 10000,
                                  "content": json.dumps({"text": TEXT}, ensure_ascii=False)},
    "B block_type+content_obj": {"block_type": 10000, "content_obj": {"text": TEXT}},
    "C block_type+content-dict": {"block_type": 10000, "content": {"text": TEXT}},
    "D type+text": {"type": "text", "text": TEXT},
    "E block_type=1+content_obj": {"block_type": 1, "content_obj": {"text": TEXT}},
    "F block_type=2+content_obj": {"block_type": 2, "content_obj": {"text": TEXT}},
    "G block_type+content_obj+id": {"block_type": 1, "content_obj": {"text": TEXT},
                                    "id": uuid.uuid4().hex},
}


def body_for(block: dict, status: int) -> dict:
    now = int(time.time() * 1000)
    return {
        "client_meta": {
            "local_conversation_id": "%d_%s" % (now, uuid.uuid4().hex),
            "conversation_id": "", "bot_id": BOT_ID,
            "last_section_id": "", "last_message_index": 0, "local_permissions": [],
        },
        "messages": [{
            "local_message_id": "%d_%s" % (now, uuid.uuid4().hex),
            "content_block": [block],
            "message_status": status,
        }],
        "option": {
            "create_time_ms": now, "need_deep_think": 1, "need_create_conversation": True,
            "answer_with_suggest": True, "is_audio": False, "tts_switch": False,
            "is_regen": False, "is_replace": False, "resend_for_regen": False,
            "scene_type": 0, "start_seq": 0, "unique_key": uuid.uuid4().hex,
            "send_message_scene": "", "collect_id": "", "select_text_action": "",
            "regen_instruction": "", "regen_query_id": [], "edit_query_id": [],
            "disable_sse_cache": False, "click_clear_context": False,
        },
    }


def try_one(cli: DoubaoClient, label: str, block: dict, status: int) -> str:
    raw = json.dumps(body_for(block, status), ensure_ascii=False)
    url, headers = cli._signed("/chat/completion", raw)
    url = url.replace("?", "?tz_name=Asia%2FShanghai&", 1)
    headers.update({"Content-Type": "application/json; encoding=utf-8",
                    "Agw-Js-Conv": "str"})
    try:
        resp = cli.http.post(url, data=raw.encode(), headers=headers, timeout=90, stream=True)
    except Exception as e:
        return "EXC %s" % e
    first = ""
    frames = []
    for frame in protocol.iter_sse_frames(
            (ln.decode("utf-8", "replace") for ln in resp.iter_lines())):
        frames.append(json.dumps(frame, ensure_ascii=False)[:200])
        if len(frames) >= 6:
            break
        if "710020202" in frames[-1]:
            break
    resp.close()
    # the first frame is often an empty heartbeat; the verdict comes later
    bad = any("710020202" in f for f in frames)
    return ("BAD " if bad else "OK  ") + " | ".join(frames)[:240]


def main() -> int:
    cli = DoubaoClient(Session.load())
    cli.bootstrap()
    for label, block in VARIANTS.items():
        for status in (1, 0):
            out = try_one(cli, label, block, status)
            ok = "710020202" not in out
            print("%-28s status=%d  %s  %s" % (label, status, "OK " if ok else "bad", out[:160]))
            if ok:
                print("\n>>> accepted:", label, "message_status =", status)
                cli.close()
                return 0
    cli.close()
    print("\nno variant accepted")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
