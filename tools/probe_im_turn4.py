"""Send the full history as multiple entries in `messages`.

The client keeps a map of messages per conversation (`sentMessages`) and
`createChatQueryUplinkBody({messages})` takes an *array*. So a continuation
probably re-sends the earlier user/assistant turns instead of relying on
server-side memory keyed by conversation_id alone.

    python tools/probe_im_turn4.py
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


def msg(text: str, status: int = 1) -> dict:
    now = int(time.time() * 1000)
    return {
        "local_message_id": "%d_%s" % (now, uuid.uuid4().hex),
        "content_block": [{"block_type": 10000,
                           "content": {"text_block": {"text": text}}}],
        "message_status": status,
    }


def send(cli: DoubaoClient, messages: list[dict], meta: dict, create: bool) -> tuple[str, dict]:
    now = int(time.time() * 1000)
    body = {
        "client_meta": meta,
        "messages": messages,
        "option": {"create_time_ms": now, "need_deep_think": 0,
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
    meta0 = {"local_conversation_id": local, "conversation_id": "", "bot_id": BOT,
             "last_section_id": "", "last_message_index": 0, "local_permissions": []}

    q1 = "犬夜叉的主角叫什么名字？只回答名字。"
    print("[turn1]", flush=True)
    t1, ack = send(cli, [msg(q1)], meta0, True)
    conv = ack.get("conversation_id", "")
    print("  ", t1[:40], "| conv:", conv)
    if not conv:
        return 1

    time.sleep(4)
    q2 = "那他的哥哥叫什么名字？只回答名字。"
    meta1 = {"local_conversation_id": local, "conversation_id": conv,
             "bot_id": BOT, "last_section_id": ack.get("section_id", ""),
             "last_message_index": 2, "local_permissions": []}

    cases = {
        "history user+assistant": [msg(q1), msg(t1, 0), msg(q2)],
        "history user only": [msg(q1), msg(q2)],
        "history assistant first": [msg(t1, 0), msg(q1), msg(q2)],
    }
    for label, messages in cases.items():
        time.sleep(4)
        try:
            t2, _ = send(cli, messages, meta1, False)
        except DoubaoError as e:
            print("%-24s ERROR %s %s" % (label, e.kind, str(e)[:110]))
            continue
        ok = "杀生丸" in t2
        print("%-24s %s  %s" % (label, "RECALL" if ok else "no    ",
                                t2[:100].replace("\n", " ")))
        if ok:
            print("\n>>> working:", label)
            cli.close()
            return 0
    cli.close()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
