"""Second sweep: the user text may live in `content`, not `content_obj`.

The server echoes our block back as `[{"block_type":10000}]`, i.e. it kept the
type and dropped the payload, so `content_obj` is not where it reads text from.
Try: block.content (dict / text_block), and message.content (JSON string).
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


def variants() -> list[tuple[str, dict]]:
    out = []
    for bt in (1, 10000):
        out.append(("blk.content.text_block bt=%d" % bt,
                    {"content_block": [{"block_type": bt,
                                        "content": {"text_block": {"text": TEXT}}}]}))
        out.append(("blk.content.text bt=%d" % bt,
                    {"content_block": [{"block_type": bt, "content": {"text": TEXT}}]}))
    out.append(("msg.content json blocks",
                {"content": json.dumps([{"block_type": 10000,
                                         "content": {"text_block": {"text": TEXT}}}],
                                       ensure_ascii=False)}))
    out.append(("msg.content plain text", {"content": TEXT}))
    out.append(("msg.text", {"text": TEXT}))
    return out


def run(cli: DoubaoClient, extra: dict) -> tuple[bool, str]:
    now = int(time.time() * 1000)
    msg = {"local_message_id": "%d_%s" % (now, uuid.uuid4().hex),
           "message_status": 1}
    msg.update(extra)
    body = {
        "client_meta": {
            "local_conversation_id": "%d_%s" % (now, uuid.uuid4().hex),
            "conversation_id": "", "bot_id": BOT_ID,
            "last_section_id": "", "last_message_index": 0, "local_permissions": [],
        },
        "messages": [msg],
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
    for frame in protocol.iter_sse_frames(
            (ln.decode("utf-8", "replace") for ln in resp.iter_lines())):
        for op in frame.get("patch_op") or []:
            for blk in (op.get("patch_value") or {}).get("content_block") or []:
                tb = (blk.get("content") or {}).get("text_block") or {}
                if tb.get("text"):
                    text += tb["text"]
        if frame.get("end_type") == 1:
            break
    resp.close()
    return (("9.11" in text) or ("9.9" in text)), text[:70]


def main() -> int:
    cli = DoubaoClient(Session.load())
    cli.bootstrap()
    for label, extra in variants():
        try:
            ok, sample = run(cli, extra)
        except Exception as e:
            print("%-34s EXC %s" % (label, e))
            continue
        print("%-34s %s  %s" % (label, "HIT " if ok else "no  ", sample))
        if ok:
            print("\n>>> working:", label, "->", json.dumps(extra, ensure_ascii=False)[:160])
            cli.close()
            return 0
        time.sleep(0.4)
    cli.close()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
