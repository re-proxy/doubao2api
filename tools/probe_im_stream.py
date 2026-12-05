"""Dump the full /chat/completion stream with the verified block shape.

Verified shape (the one that actually delivers the question):

    messages[0].content_block = [{
        "block_type": 10000,
        "content": {"text_block": {"text": "<question>"}}
    }]

Reports the real conversation_id and every block_type seen, so we can tell
whether a reasoning block exists in this protocol.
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

from doubao_client import protocol  # noqa: E402
from doubao_client.client import DoubaoClient  # noqa: E402
from doubao_client.session import Session  # noqa: E402

PROMPT = "9.11 和 9.9 哪个大？请先仔细思考再回答。"
BOT_ID = "7338286299411103781"


def main() -> int:
    cli = DoubaoClient(Session.load())
    cli.bootstrap()
    now = int(time.time() * 1000)
    body = {
        "client_meta": {
            "local_conversation_id": "%d_%s" % (now, uuid.uuid4().hex),
            "conversation_id": "", "bot_id": BOT_ID,
            "last_section_id": "", "last_message_index": 0, "local_permissions": [],
        },
        "messages": [{
            "local_message_id": "%d_%s" % (now, uuid.uuid4().hex),
            "content_block": [{"block_type": 10000,
                               "content": {"text_block": {"text": PROMPT}}}],
            "message_status": 1,
        }],
        "option": {"create_time_ms": now, "need_deep_think": 1,
                   "need_create_conversation": True, "answer_with_suggest": True,
                   "is_audio": False, "tts_switch": False, "is_regen": False,
                   "is_replace": False, "resend_for_regen": False, "scene_type": 0,
                   "start_seq": 0, "unique_key": uuid.uuid4().hex,
                   "send_message_scene": "", "collect_id": "", "select_text_action": "",
                   "regen_instruction": "", "regen_query_id": [], "edit_query_id": [],
                   "disable_sse_cache": False, "click_clear_context": False},
    }
    raw = json.dumps(body, ensure_ascii=False)
    url, headers = cli._signed("/chat/completion", raw)
    url = url.replace("?", "?tz_name=Asia%2FShanghai&", 1)
    headers.update({"Content-Type": "application/json; encoding=utf-8",
                    "Agw-Js-Conv": "str"})
    resp = cli.http.post(url, data=raw.encode(), headers=headers, timeout=120, stream=True)

    conv = ""
    text = ""
    blocks: dict[int, int] = {}
    for frame in protocol.iter_sse_frames(
            (ln.decode("utf-8", "replace") for ln in resp.iter_lines())):
        meta = frame.get("ack_client_meta") or {}
        if meta.get("conversation_id"):
            conv = meta["conversation_id"]
            print("conversation_id:", conv)
        for op in frame.get("patch_op") or []:
            for blk in (op.get("patch_value") or {}).get("content_block") or []:
                bt = blk.get("block_type")
                blocks[bt] = blocks.get(bt, 0) + 1
                tb = (blk.get("content") or {}).get("text_block") or {}
                if tb.get("text"):
                    text += tb["text"]
        if frame.get("end_type") == 1:
            print("end_type=1 (message finished)")
            break
    resp.close()
    print("block types seen:", blocks)
    print("answer:", text[:300].replace("\n", " "))
    cli.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
