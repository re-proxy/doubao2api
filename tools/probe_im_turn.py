"""Find what a continuation request needs beyond conversation_id.

Turn 1 gives us conversation_id, section_id and message_index. Turn 2 sending
only conversation_id does not recall the first message, so try carrying the
section/index fields too.

    python tools/probe_im_turn.py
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


def send(cli: DoubaoClient, text: str, meta: dict, create: bool) -> tuple[str, dict, str]:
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
                   "need_create_conversation": create,
                   "answer_with_suggest": False, "is_audio": False,
                   "tts_switch": False, "is_regen": False, "is_replace": False,
                   "resend_for_regen": False, "scene_type": 0, "start_seq": 0,
                   "unique_key": uuid.uuid4().hex, "send_message_scene": "",
                   "collect_id": "", "select_text_action": "", "regen_instruction": "",
                   "regen_query_id": [], "edit_query_id": [],
                   "disable_sse_cache": False, "click_clear_context": False},
    }
    raw = json.dumps(body, ensure_ascii=False)
    url, headers = cli._signed("/chat/completion", raw)
    url = url.replace("?", "?tz_name=Asia%2FShanghai&", 1)
    headers.update({"Content-Type": "application/json; encoding=utf-8",
                    "Agw-Js-Conv": "str"})
    resp = cli.http.post(url, data=raw.encode(), headers=headers, timeout=90, stream=True)
    out = ""
    ack: dict = {}
    for obj in im.iter_frames(resp):
        d = im.decode(obj)
        if d.conversation_id and not ack:
            ack = obj.get("ack_client_meta") or {}
        out += d.text
        if d.kind == "finish":
            break
    resp.close()
    return out, ack, ""


def main() -> int:
    cli = DoubaoClient(Session.load())
    cli.bootstrap()
    now = int(time.time() * 1000)
    meta = {"local_conversation_id": "%d_%s" % (now, uuid.uuid4().hex),
            "conversation_id": "", "bot_id": BOT, "last_section_id": "",
            "last_message_index": 0, "local_permissions": []}

    print("[turn1] ...", flush=True)
    t1, ack, _ = send(cli, "我叫小明，请记住。只回复\"好的\"", meta, create=True)
    print("  text:", t1[:60])
    print("  ack :", json.dumps(ack, ensure_ascii=False)[:300])
    conv = ack.get("conversation_id") or ""
    section = ack.get("section_id") or ""
    if not conv:
        print("no conversation_id; abort")
        return 1

    time.sleep(5)

    variants = {
        "id only": {"local_conversation_id": "%d_%s" % (now, uuid.uuid4().hex),
                    "conversation_id": conv, "bot_id": BOT,
                    "last_section_id": "", "last_message_index": 0,
                    "local_permissions": []},
        "id + section + index": {"local_conversation_id": "%d_%s" % (now, uuid.uuid4().hex),
                                 "conversation_id": conv, "bot_id": BOT,
                                 "last_section_id": section, "last_message_index": 2,
                                 "local_permissions": []},
        "id + section": {"local_conversation_id": "%d_%s" % (now, uuid.uuid4().hex),
                         "conversation_id": conv, "bot_id": BOT,
                         "last_section_id": section, "last_message_index": 0,
                         "local_permissions": []},
    }
    for label, m in variants.items():
        try:
            t2, ack2, _ = send(cli, "我叫什么名字？", m, create=False)
        except DoubaoError as e:
            print("%-22s ERROR %s %s" % (label, e.kind, str(e)[:120]))
            continue
        ok = "小明" in t2
        print("%-22s %s  %s" % (label, "RECALL" if ok else "no    ", t2[:100].replace("\n", " ")))
        if ok:
            print("\n>>> working:", label)
            cli.close()
            return 0
        time.sleep(5)

    cli.close()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
