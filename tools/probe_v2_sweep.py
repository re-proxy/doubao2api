"""Pin down what proto_version=2 needs.

With the browser's headers+query, proto_version=2 returns 710020702 (system
error) instead of 710022004 (throttled) — the request is now *classified*
differently, so the gate is cleared and something in the block-mode request is
malformed. Sweep the plausible knobs one at a time.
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

import requests  # noqa: E402

from doubao_client import im_protocol as im  # noqa: E402
from doubao_client.session import Session  # noqa: E402
from probe_bisect import BASE, browser_parts, CURL  # noqa: E402


def payload_for(**over) -> str:
    now = int(time.time() * 1000)
    opt = {"create_time_ms": now, "need_deep_think": 1,
           "need_create_conversation": True, "answer_with_suggest": True,
           "is_audio": False, "tts_switch": False, "is_regen": False,
           "is_replace": False, "resend_for_regen": False, "scene_type": 0,
           "start_seq": 0, "unique_key": uuid.uuid4().hex,
           "send_message_scene": "", "collect_id": "", "select_text_action": "",
           "regen_instruction": "", "regen_query_id": [], "edit_query_id": [],
           "disable_sse_cache": False, "click_clear_context": False}
    opt.update(over)
    return json.dumps({
        "client_meta": {"local_conversation_id": "%d_%s" % (now, uuid.uuid4().hex),
                        "conversation_id": "", "bot_id": im.DEFAULT_BOT_ID,
                        "last_section_id": "", "last_message_index": 0,
                        "local_permissions": []},
        "messages": [{"local_message_id": "%d_%s" % (now, uuid.uuid4().hex),
                      "content_block": [{"block_type": 10000,
                                         "content": {"text_block": {"text": "在吗"}}}],
                      "message_status": 1}],
        "option": opt,
    }, ensure_ascii=False)


def probe(headers, cookies, url, label: str, payload: str) -> str:
    try:
        r = requests.post(url, headers=headers, cookies=cookies,
                          data=payload.encode(), timeout=90, stream=True)
    except Exception as e:
        return "%s EXC %s" % (label, e)
    verdict = "%s: no signal" % label
    for line in r.iter_lines(decode_unicode=True):
        if not line or not line.startswith("data:"):
            continue
        raw = line[5:].strip()
        if not raw or raw == "[DONE]":
            continue
        try:
            obj = json.loads(raw)
        except Exception:
            continue
        if obj.get("error_code"):
            verdict = "%s: ERROR %s %s" % (label, obj["error_code"],
                                           str(obj.get("error_msg"))[:40])
            break
        if obj.get("ack_client_meta"):
            verdict = "%s: OK conv=%s" % (label,
                                          obj["ack_client_meta"].get("conversation_id"))
            break
        if obj.get("blocks") or obj.get("proto_version") is not None:
            verdict = "%s: OK frame=%s" % (label, json.dumps(obj)[:80])
            break
        if obj.get("content"):
            verdict = "%s: OK content" % label
            break
    r.close()
    return verdict


def main() -> int:
    bheaders, bcookies, burl = browser_parts(CURL)
    sess = Session.load()
    merged = dict(sess.cookies)
    merged.update(bcookies)
    query = burl.split("?", 1)[1] if "?" in burl else ""
    url = BASE + "/chat/completion?" + query

    cases = [
        ("proto=2", payload_for(proto_version=2)),
        ("proto=2 launch_stage=1", payload_for(proto_version=2, launch_stage=1)),
        ("proto=2 memory_type=2", payload_for(proto_version=2, memory_type=2)),
        ("proto=1", payload_for(proto_version=1)),
        ("proto none + memory_type=2", payload_for(memory_type=2)),
    ]
    for label, payload in cases:
        print(probe(bheaders, merged, url, label, payload), flush=True)
        time.sleep(14)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
