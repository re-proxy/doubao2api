"""Is the throttle about OUR request, not the account?

The user can chat in the real web UI right now, so the account and IP are fine.
That points at two things we hardcoded without proof:

  * ``bot_id``: we always send 7338286299411103781, which the original project
    used for the *image extension*, not for plain chat;
  * ``need_create_conversation``: every probe made a brand-new conversation, and
    dozens of them in minutes may be what "rate limited" refers to.

Two experiments, one request each, spaced out:

  1. continue an OLD conversation_id that worked earlier (no new conversation)
  2. start a new one WITHOUT bot_id

    python tools/probe_bot.py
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
from doubao_client.client import DoubaoClient  # noqa: E402
from doubao_client.session import Session  # noqa: E402

# a conversation that demonstrably worked earlier in this session
OLD_CONV = "38458596310568194"


def send(cli: DoubaoClient, text: str, *, conv: str, bot_id: str, label: str) -> None:
    now = int(time.time() * 1000)
    body = {
        "client_meta": {"local_conversation_id": "%d_%s" % (now, uuid.uuid4().hex),
                        "conversation_id": conv, "bot_id": bot_id,
                        "last_section_id": "", "last_message_index": 0,
                        "local_permissions": []},
        "messages": [{"local_message_id": "%d_%s" % (now, uuid.uuid4().hex),
                      "content_block": [{"block_type": 10000,
                                         "content": {"text_block": {"text": text}}}],
                      "message_status": 1}],
        "option": {"create_time_ms": now, "need_deep_think": 0,
                   "need_create_conversation": not bool(conv),
                   "answer_with_suggest": False, "is_audio": False,
                   "tts_switch": False, "is_regen": False, "is_replace": False,
                   "resend_for_regen": False, "scene_type": 0, "start_seq": 0,
                   "unique_key": uuid.uuid4().hex, "send_message_scene": "",
                   "collect_id": "", "select_text_action": "",
                   "regen_instruction": "", "regen_query_id": [],
                   "edit_query_id": [], "disable_sse_cache": False,
                   "click_clear_context": False},
    }
    raw = json.dumps(body, ensure_ascii=False)
    url, headers = cli._signed("/chat/completion", raw)
    url = url.replace("?", "?tz_name=Asia%2FShanghai&", 1)
    headers.update({"Content-Type": "application/json; encoding=utf-8",
                    "Agw-Js-Conv": "str"})
    resp = cli.http.post(url, data=raw.encode(), headers=headers, timeout=90, stream=True)
    out, err, conv_id = "", "", ""
    for obj in im.iter_frames(resp):
        d = im.decode(obj)
        if d.conversation_id:
            conv_id = d.conversation_id
        if d.kind == "error":
            err = "%s %s" % (d.error_code, d.error_message[:60])
            break
        out += d.text
        if d.kind == "finish":
            break
    resp.close()
    print("%-28s bot=%-20r conv=%-18s -> %s"
          % (label, bot_id or "(none)", conv or "new",
             ("ERROR " + err) if err else ("OK: " + (out[:60] or "empty"))))


def main() -> int:
    cli = DoubaoClient(Session.load())
    cli.bootstrap()

    print("[1] continue an old conversation, bot_id as before")
    send(cli, "在吗？", conv=OLD_CONV, bot_id=im.DEFAULT_BOT_ID, label="old conv + bot")
    time.sleep(12)

    print("[2] new conversation WITHOUT bot_id")
    send(cli, "在吗？", conv="", bot_id="", label="new conv + no bot")
    time.sleep(12)

    print("[3] new conversation with empty-string bot_id")
    send(cli, "在吗？", conv="", bot_id="", label="new conv + empty bot")

    cli.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
