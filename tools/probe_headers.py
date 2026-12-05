"""Diff our request headers against the browser's exported cURL.

Every request we send is rejected with the same 710022004 while the same account
works in the browser. Same cookies, same device identity, different result — so
compare the *headers* literally, and try adding the ones we never send.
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

from doubao_client import im_protocol as im  # noqa: E402
from doubao_client import params  # noqa: E402
from doubao_client.client import DoubaoClient  # noqa: E402
from doubao_client.session import Session  # noqa: E402

CURL = Path(r"F:\Doubao_sandbox\url.txt")


def headers_from_curl(path: Path) -> dict[str, str]:
    text = re.sub(r"\^(.)", r"\1", path.read_text(encoding="utf-8", errors="replace"))
    out: dict[str, str] = {}
    for m in re.finditer(r"-H\s+[\"']([^:\"']+):\s*([^\"']*)[\"']", text):
        name = m.group(1).strip()
        if name.lower() == "cookie":
            continue
        out[name] = m.group(2).strip()
    return out


def body() -> str:
    now = int(time.time() * 1000)
    return json.dumps({
        "client_meta": {"local_conversation_id": "%d_%s" % (now, uuid.uuid4().hex),
                        "conversation_id": "", "bot_id": im.DEFAULT_BOT_ID,
                        "last_section_id": "", "last_message_index": 0,
                        "local_permissions": []},
        "messages": [{"local_message_id": "%d_%s" % (now, uuid.uuid4().hex),
                      "content_block": [{"block_type": 10000,
                                         "content": {"text_block": {"text": "在吗？"}}}],
                      "message_status": 1}],
        "option": {"create_time_ms": now, "need_deep_think": 0,
                   "need_create_conversation": True, "answer_with_suggest": False,
                   "is_audio": False, "tts_switch": False, "is_regen": False,
                   "is_replace": False, "resend_for_regen": False, "scene_type": 0,
                   "start_seq": 0, "unique_key": uuid.uuid4().hex,
                   "send_message_scene": "", "collect_id": "", "select_text_action": "",
                   "regen_instruction": "", "regen_query_id": [], "edit_query_id": [],
                   "disable_sse_cache": False, "click_clear_context": False},
    }, ensure_ascii=False)


def run(cli: DoubaoClient, extra: dict[str, str], label: str) -> None:
    raw = body()
    url, signed = cli._signed("/chat/completion", raw)
    url = url.replace("?", "?tz_name=Asia%2FShanghai&", 1)
    headers = {"Content-Type": "application/json; encoding=utf-8", "Agw-Js-Conv": "str"}
    headers.update(signed)
    for k, v in extra.items():
        if k.lower() not in ("cookie", "content-length", "content-type"):
            headers[k] = v
    resp = cli.http.post(url, data=raw.encode(), headers=headers, timeout=90, stream=True)
    err, out = "", ""
    for obj in im.iter_frames(resp):
        d = im.decode(obj)
        if d.kind == "error":
            err = "%s %s" % (d.error_code, d.error_message[:50])
            break
        out += d.text
        if d.kind == "finish":
            break
    resp.close()
    print("%-34s -> %s" % (label, ("ERROR " + err) if err else ("OK: " + out[:50] or "empty")))


def main() -> int:
    hdrs = headers_from_curl(CURL)
    print("browser headers (%d):" % len(hdrs))
    for k in hdrs:
        print("   ", k)
    cli = DoubaoClient(Session.load())
    cli.bootstrap()

    ours = {"Content-Type", "Agw-Js-Conv", "X-Bogus", "X-MS-STUB", "Referer", "Origin"}
    missing = {k: v for k, v in hdrs.items() if k not in ours}
    print("\nwe never send:", ", ".join(sorted(missing)) or "(none)")

    run(cli, {}, "as we do now")
    time.sleep(10)
    run(cli, missing, "as we do now + all browser headers")
    cli.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
