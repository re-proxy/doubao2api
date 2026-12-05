"""Continuation using the conversation state from /im/conversation/info.

Hypothesis: the server ignores conversation_id alone because client_meta also
needs last_section_id / last_message_index taken from the conversation's current
state, plus the SAME local_conversation_id used when the conversation was created
(which, for our first turn, we generated ourselves).

    python tools/probe_im_turn3.py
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


def send(cli: DoubaoClient, text: str, meta: dict, create: bool) -> tuple[str, dict]:
    now = int(time.time() * 1000)
    body = {
        "client_meta": meta,
        "messages": [{
            "local_message_id": "%d_%s" % (now, uuid.uuid4().hex),
            "content_block": [{"block_type": 10000,
                               "content": {"text_block": {"text": text}}}],
            "message_status": 1,
        }],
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


def conv_state(cli: DoubaoClient, conv: str) -> dict:
    body = {"cmd": 0,
            "uplink_body": {"get_conv_info_uplink_body": {"conversation_id": conv}},
            "sequence_id": uuid.uuid4().hex, "channel": 2, "version": "1"}
    raw = json.dumps(body, ensure_ascii=False)
    url, headers = cli._signed("/im/conversation/info", raw)
    headers.update({"Content-Type": "application/json; encoding=utf-8",
                    "Agw-Js-Conv": "str"})
    r = cli.http.post(url, data=raw.encode(), headers=headers, timeout=40)
    node = ((r.json().get("downlink_body") or {}).get("get_conv_info_downlink_body") or {})
    return node.get("conversation_info") or {}


def main() -> int:
    cli = DoubaoClient(Session.load())
    cli.bootstrap()
    local = "%d_%s" % (int(time.time() * 1000), uuid.uuid4().hex)
    meta = {"local_conversation_id": local, "conversation_id": "", "bot_id": BOT,
            "last_section_id": "", "last_message_index": 0, "local_permissions": []}

    print("[turn1] ...", flush=True)
    t1, ack = send(cli, "犬夜叉的主角叫什么名字？只回答名字。", meta, True)
    conv = ack.get("conversation_id", "")
    print("  ", t1[:40], "| conv:", conv)
    if not conv:
        return 1

    time.sleep(4)
    state = conv_state(cli, conv)
    section = state.get("last_section_id") or ack.get("section_id") or ""
    index = state.get("latest_index") or 2
    print("  state: section=%s latest_index=%s type=%s"
          % (section, index, state.get("conversation_type")))

    tries = [
        ("state fields", {"local_conversation_id": local, "conversation_id": conv,
                          "bot_id": BOT, "last_section_id": section,
                          "last_message_index": int(index), "local_permissions": []}),
        ("state + new local", {"local_conversation_id": "%d_%s" % (int(time.time() * 1000),
                                                                   uuid.uuid4().hex),
                               "conversation_id": conv, "bot_id": BOT,
                               "last_section_id": section,
                               "last_message_index": int(index), "local_permissions": []}),
    ]
    for label, m in tries:
        time.sleep(4)
        try:
            t2, a2 = send(cli, "那他的哥哥叫什么名字？只回答名字。", m, False)
        except DoubaoError as e:
            print("%-18s ERROR %s %s" % (label, e.kind, str(e)[:120]))
            continue
        ok = ("杀生丸" in t2) or ("哥哥" in t2 and "没" not in t2[:12])
        print("%-18s %s  %s" % (label, "RECALL" if ok else "no    ",
                                t2[:100].replace("\n", " ")))
        if ok:
            print("\n>>> working:", label)
            cli.close()
            return 0
    cli.close()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
