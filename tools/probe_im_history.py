"""Is any history visible at all? Ask the model what we just asked it.

Turn 1 -> turn 2 (different question) -> turn 3: "我上一条问了你什么？"
If turn 3 can quote turn 2, history works and only our turn-2 metadata was off.
If it cannot, the conversation has no server-side memory at all from our side.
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
cli: DoubaoClient


def send(text: str, conv: str, local: str, section: str, index: int) -> tuple[str, dict]:
    now = int(time.time() * 1000)
    body = {
        "client_meta": {"local_conversation_id": local, "conversation_id": conv,
                        "bot_id": BOT, "last_section_id": section,
                        "last_message_index": index, "local_permissions": []},
        "messages": [{
            "local_message_id": "%d_%s" % (now, uuid.uuid4().hex),
            "content_block": [{"block_type": 10000,
                               "content": {"text_block": {"text": text}}}],
            "message_status": 1,
        }],
        "option": {"create_time_ms": now, "need_deep_think": 0,
                   "need_create_conversation": not conv, "answer_with_suggest": False,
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
    global cli
    cli = DoubaoClient(Session.load())
    cli.bootstrap()
    local = "%d_%s" % (int(time.time() * 1000), uuid.uuid4().hex)

    t1, a1 = send("犬夜叉的主角叫什么名字？只回答名字。", "", local, "", 0)
    conv, sec = a1.get("conversation_id", ""), a1.get("section_id", "")
    print("turn1:", t1[:60], "| conv:", conv)
    if not conv:
        return 1

    time.sleep(5)
    t2, a2 = send("那他的哥哥叫什么名字？只回答名字。", conv, local, sec, 2)
    print("turn2:", t2[:80])
    sec = a2.get("section_id", sec) or sec

    time.sleep(5)
    t3, _ = send("我前面两个问题分别问的是什么？简短复述。", conv, local, sec, 4)
    print("turn3:", t3[:200].replace("\n", " "))

    sees_turn2 = ("哥哥" in t3) or ("杀生丸" in t3)
    sees_turn1 = ("犬夜叉" in t3)
    print("\n  history of turn2 visible:", sees_turn2)
    print("  history of turn1 visible:", sees_turn1)
    cli.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
