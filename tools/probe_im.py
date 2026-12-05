"""Call the client's REAL chat endpoint (/chat/completion) and dump the stream.

Everything until now used `/samantha/chat/completion`, which is a side endpoint:
it answers, but it never returns a conversation_id and never emits the reasoning
channel. The desktop client's main engine lives in `e02730_2735.js` (module paths
preserved: `../../im-sdk/protocol/src/transform/uplink.ts`) and posts to
`/chat/completion` with an uplink body of

    {client_meta, messages:[{local_message_id, content_block, message_status}], option}

then continues asynchronously on `/chat/async/chunk_stream`.

    python tools/probe_im.py [--raw]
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

PROMPT = "9.11 鍜?9.9 鍝釜澶э紵璇峰厛浠旂粏鎬濊€冨啀鍥炵瓟銆?
BOT_ID = "7338286299411103781"


def build(text: str, deep: int = 1) -> dict:
    """Mirror of createChatQueryUplinkBody() in uplink.ts."""
    now = int(time.time() * 1000)
    local_conv = "%d_%s" % (now, uuid.uuid4().hex)
    return {
        "client_meta": {
            "local_conversation_id": local_conv,
            "conversation_id": "",
            "bot_id": BOT_ID,
            "last_section_id": "",
            "last_message_index": 0,
            "local_permissions": [],
        },
        "messages": [{
            "local_message_id": "%d_%s" % (now, uuid.uuid4().hex),
            # verified against the live endpoint: the block carries content_obj,
            # and the payload is text_block.text (same shape the stream returns).
            "content_block": [{
                "block_type": 10000,
                "content": {"text_block": {"text": text}},
            }],
            "message_status": 1,
        }],
        "option": {
            "send_message_scene": "",
            "create_time_ms": now,
            "collect_id": "",
            "is_audio": False,
            "answer_with_suggest": True,
            "tts_switch": False,
            "need_deep_think": deep,
            "click_clear_context": False,
            "from_suggest": False,
            "is_regen": False,
            "is_replace": False,
            "is_from_click_option": False,
            "is_from_click_softlink": False,
            "disable_sse_cache": False,
            "select_text_action": "",
            "is_select_text": False,
            "resend_for_regen": False,
            "scene_type": 0,
            "unique_key": uuid.uuid4().hex,
            "start_seq": 0,
            "need_create_conversation": True,
            "regen_query_id": [],
            "edit_query_id": [],
            "regen_instruction": "",
        },
    }


def main() -> int:
    raw_mode = "--raw" in sys.argv
    cli = DoubaoClient(Session.load())
    cli.bootstrap()
    body = build(PROMPT, deep=1)
    raw = json.dumps(body, ensure_ascii=False)

    q = dict(params.common_params(cli.session))
    q["tz_name"] = "Asia/Shanghai"
    headers = {"Content-Type": "application/json; encoding=utf-8",
               "Agw-Js-Conv": "str"}
    url, sig = cli._signed("/chat/completion", raw)
    headers.update(sig)
    url = url.replace("?", "?tz_name=Asia%2FShanghai&", 1)

    print("POST /chat/completion")
    resp = cli.http.post(url, data=raw.encode(), headers=headers, timeout=120, stream=True)
    print("status:", resp.status_code, resp.headers.get("content-type"))
    if "event-stream" not in (resp.headers.get("content-type") or ""):
        print((resp.text or "")[:1200])
        return 1

    n = 0
    for frame in protocol.iter_sse_frames(
            (ln.decode("utf-8", "replace") for ln in resp.iter_lines())):
        n += 1
        if raw_mode:
            print(json.dumps(frame, ensure_ascii=False)[:500])
        else:
            print(json.dumps(frame, ensure_ascii=False)[:400])
        if n >= 40:
            print("... (truncated)")
            break
    print("frames:", n)
    resp.close()
    cli.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
