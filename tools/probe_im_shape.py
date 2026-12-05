"""Find the block_type/content shape that actually delivers the user's question.

The stream returns assistant text as block_type 10000 with content
{"text_block": {"text": ...}}, but echoing our request back shows the server
kept only `block_type` — i.e. it did not recognise our user block, so the model
answered a greeting instead of the question.

Success criterion: the reply mentions 9.11 / 9.9 (i.e. it actually saw the text).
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

TEXT = "9.11 和 9.9 哪个大？只回答哪个更大。"
BOT_ID = "7338286299411103781"

BLOCK_TYPES = [1, 2, 10000, 10001, 10002]
SHAPES = {
    "text_block": lambda t: {"text_block": {"text": t}},
    "text": lambda t: {"text": t},
}


def run(cli: DoubaoClient, block_type: int, shape: str) -> tuple[bool, str]:
    now = int(time.time() * 1000)
    body = {
        "client_meta": {
            "local_conversation_id": "%d_%s" % (now, uuid.uuid4().hex),
            "conversation_id": "", "bot_id": BOT_ID,
            "last_section_id": "", "last_message_index": 0, "local_permissions": [],
        },
        "messages": [{
            "local_message_id": "%d_%s" % (now, uuid.uuid4().hex),
            "content_block": [{"block_type": block_type,
                               "content_obj": SHAPES[shape](TEXT)}],
            "message_status": 1,
        }],
        "option": {"create_time_ms": now, "need_deep_think": 1,
                   "need_create_conversation": True, "answer_with_suggest": False,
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
    resp = cli.http.post(url, data=raw.encode(), headers=headers, timeout=90, stream=True)
    text = ""
    echo = ""
    for frame in protocol.iter_sse_frames(
            (ln.decode("utf-8", "replace") for ln in resp.iter_lines())):
        if not echo and isinstance(frame.get("message"), dict):
            echo = str(frame["message"].get("content"))[:80]
        for op in frame.get("patch_op") or []:
            pv = op.get("patch_value") or {}
            for blk in pv.get("content_block") or []:
                tb = (blk.get("content") or {}).get("text_block") or {}
                if tb.get("text"):
                    text += tb["text"]
        if frame.get("end_type") == 1:
            break
    resp.close()
    ok = ("9.11" in text) or ("9.9" in text)
    return ok, (text[:80] or echo)


def main() -> int:
    cli = DoubaoClient(Session.load())
    cli.bootstrap()
    for shape in SHAPES:
        for bt in BLOCK_TYPES:
            try:
                ok, sample = run(cli, bt, shape)
            except Exception as e:
                print("%-10s bt=%-6d EXC %s" % (shape, bt, e))
                continue
            print("%-10s bt=%-6d %s  %s" % (shape, bt, "HIT " if ok else "no  ", sample))
            if ok:
                print("\n>>> working: block_type=%d content_obj=%s" % (bt, shape))
                cli.close()
                return 0
            time.sleep(0.5)
    cli.close()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
