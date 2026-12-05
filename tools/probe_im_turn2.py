"""Continuation needs the SAME local_conversation_id as turn 1.

The client keeps one local_conversation_id per conversation and sends it on every
turn; a fresh uuid apparently makes the server treat the request as a new
conversation even when conversation_id is set.

    python tools/probe_im_turn2.py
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

from doubao_client import im_protocol as im  # noqa: E402
from doubao_client.client import DoubaoClient, DoubaoError  # noqa: E402
from doubao_client.session import Session  # noqa: E402

BOT = im.DEFAULT_BOT_ID


def send(cli, text, meta, create):
    now = int(time.time() * 1000)
    body = {
        "client_meta": meta,
        "messages": [{
            "local_message_id": "%d_%s" % (now, uuid.uuid4().hex),
            "content_block": [{"block_type": 10000,
                               "content": {"text_block": {"text": text}}}],
            "message_status": 1,
        }],
        "option": {"create_time_ms": now, "need_deep_think": 1,
                   "need_create_conversation": create, "answer_with_suggest": False,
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
    out, ack = "", {}
    for obj in im.iter_frames(resp):
        d = im.decode(obj)
        if d.conversation_id and not ack:
            ack = obj.get("ack_client_meta") or {}
        out += d.text
        if d.kind == "finish":
            break
    resp.close()
    return out, ack


def main() -> int:
    cli = DoubaoClient(Session.load())
    cli.bootstrap()
    local = "%d_%s" % (int(time.time() * 1000), uuid.uuid4().hex)
    meta = {"local_conversation_id": local, "conversation_id": "", "bot_id": BOT,
            "last_section_id": "", "last_message_index": 0, "local_permissions": []}

    print("[turn1] ...", flush=True)
    t1, ack = send(cli, "我叫小明，请记住。只回复\"好的\"", meta, True)
    conv = ack.get("conversation_id") or ""
    section = ack.get("section_id") or ""
    print("  text:", t1[:50], "| conv:", conv, "| section:", section)
    if not conv:
        return 1

    time.sleep(5)
    print("[turn2] same local_conversation_id + conversation_id", flush=True)
    meta2 = {"local_conversation_id": local, "conversation_id": conv, "bot_id": BOT,
             "last_section_id": section, "last_message_index": 2, "local_permissions": []}
    try:
        t2, ack2 = send(cli, "我叫什么名字？", meta2, False)
    except DoubaoError as e:
        print("  ERROR", e.kind, str(e)[:150])
        return 1
    print("  text:", t2[:120].replace("\n", " "))
    print("  ack :", json.dumps(ack2, ensure_ascii=False)[:200])
    ok = "小明" in t2
    print("\n  =>", "RECALL OK" if ok else "still no recall")
    cli.close()
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
