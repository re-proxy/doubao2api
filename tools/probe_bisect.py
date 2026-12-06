"""Same cookie, browser headers, chat endpoint — bisect what trips 710022004.

The exported cURL replays fine (status_code 0), so the session is valid. What
differs is our chat request. Start from the browser's own header set (taken from
the cURL) and remove pieces until it fails, instead of guessing what to add.

    python tools/probe_bisect.py
"""

from __future__ import annotations

import json
import re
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

CURL = Path(r"F:\Doubao_sandbox\url.txt")
BASE = "https://www.doubao.com"


def browser_parts(path: Path) -> tuple[dict[str, str], dict[str, str], str]:
    """Return (headers, cookies, url) from the exported cURL."""
    text = re.sub(r"\^(.)", r"\1", path.read_text(encoding="utf-8", errors="replace"))
    text = text.replace("\\\r\n", " ").replace("\\\n", " ")
    headers: dict[str, str] = {}
    for m in re.finditer(r"-H\s+[\"']([^:\"']+):\s*([^\"']*)[\"']", text):
        headers[m.group(1).strip()] = m.group(2).strip()
    url = re.search(r"https?://[^\s\"']+", text)
    cookies: dict[str, str] = {}
    raw_cookie = headers.pop("cookie", None) or headers.pop("Cookie", None) or ""
    for part in raw_cookie.split(";"):
        if "=" in part:
            k, v = part.split("=", 1)
            cookies[k.strip()] = v.strip()
    return headers, cookies, url.group(0) if url else ""


def body_v2(conv: str = "") -> str:
    now = int(time.time() * 1000)
    return json.dumps({
        "client_meta": {"local_conversation_id": "%d_%s" % (now, uuid.uuid4().hex),
                        "conversation_id": conv, "bot_id": im.DEFAULT_BOT_ID,
                        "last_section_id": "", "last_message_index": 0,
                        "local_permissions": []},
        "messages": [{"local_message_id": "%d_%s" % (now, uuid.uuid4().hex),
                      "content_block": [{"block_type": 10000,
                                         "content": {"text_block": {"text": "在吗"}}}],
                      "message_status": 1}],
        "option": {"create_time_ms": now, "need_deep_think": 1,
                   "need_create_conversation": not bool(conv),
                   "answer_with_suggest": True, "is_audio": False,
                   "tts_switch": False, "is_regen": False, "is_replace": False,
                   "resend_for_regen": False, "scene_type": 0, "start_seq": 0,
                   "unique_key": uuid.uuid4().hex, "send_message_scene": "",
                   "collect_id": "", "select_text_action": "",
                   "regen_instruction": "", "regen_query_id": [],
                   "edit_query_id": [], "disable_sse_cache": False,
                   "click_clear_context": False, "proto_version": 2},
    }, ensure_ascii=False)


def call(label: str, url: str, headers: dict[str, str], cookies: dict[str, str],
         payload: str) -> str:
    h = dict(headers)
    h.setdefault("Accept", "text/event-stream")
    try:
        r = requests.post(url, headers=h, cookies=cookies,
                          data=payload.encode(), timeout=90, stream=True)
    except Exception as e:
        return "%s: EXC %s" % (label, e)
    first = ""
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
            return "%s: ERROR %s %s" % (label, obj["error_code"],
                                        str(obj.get("error_msg"))[:40])
        if obj.get("ack_client_meta"):
            first = "OK conv=%s" % obj["ack_client_meta"].get("conversation_id")
            break
        if obj.get("content") or obj.get("blocks"):
            first = "OK (stream)"
            break
    r.close()
    return "%s: %s" % (label, first or "no signal")


def main() -> int:
    bheaders, bcookies, burl = browser_parts(CURL)
    print("browser cookies:", len(bcookies), "| headers:", len(bheaders))
    print("browser url path:", burl.split("?")[0])

    sess = Session.load()
    merged = dict(sess.cookies)
    merged.update(bcookies)
    print("merged cookies:", len(merged))

    # use the browser's own query string shape, only swapping the path
    query = burl.split("?", 1)[1] if "?" in burl else ""
    url = BASE + "/chat/completion?" + query

    payload = body_v2()
    print("\n[A] browser headers + browser query + ours body (proto 2)")
    print("   ", call("A", url, bheaders, merged, payload))
    time.sleep(15)

    print("[B] same, but proto_version omitted")
    payload_b = json.loads(payload)
    payload_b["option"].pop("proto_version", None)
    print("   ", call("B", url, bheaders, merged,
                      json.dumps(payload_b, ensure_ascii=False)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
