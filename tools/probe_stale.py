"""Is the cookie itself blocked, or only our request?

Sends the same /chat/completion uplink twice: once with the client fingerprint
we normally use, once with a plain browser fingerprint taken from the exported
cURL. If both fail the account/cookie is flagged; if only ours fails, the
fingerprint is the difference.

    python tools/probe_stale.py
"""

from __future__ import annotations

import json
import sys
import time
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

import requests  # noqa: E402

from doubao_client import im_protocol as im  # noqa: E402
from doubao_client import params  # noqa: E402
from doubao_client.signer import Signer  # noqa: E402
from doubao_client.session import Session  # noqa: E402

BROWSER_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:161.0) "
              "Gecko/20100101 Firefox/161.0")


def build() -> str:
    now = int(time.time() * 1000)
    body = {
        "client_meta": {"local_conversation_id": "%d_%s" % (now, uuid.uuid4().hex),
                        "conversation_id": "", "bot_id": im.DEFAULT_BOT_ID,
                        "last_section_id": "", "last_message_index": 0,
                        "local_permissions": []},
        "messages": [{"local_message_id": "%d_%s" % (now, uuid.uuid4().hex),
                      "content_block": [{"block_type": 10000,
                                         "content": {"text_block": {"text": "测试"}}}],
                      "message_status": 1}],
        "option": {"create_time_ms": now, "need_deep_think": 0,
                   "need_create_conversation": True, "answer_with_suggest": False,
                   "is_audio": False, "tts_switch": False, "is_regen": False,
                   "is_replace": False, "resend_for_regen": False, "scene_type": 0,
                   "start_seq": 0, "unique_key": uuid.uuid4().hex,
                   "send_message_scene": "", "collect_id": "", "select_text_action": "",
                   "regen_instruction": "", "regen_query_id": [], "edit_query_id": [],
                   "disable_sse_cache": False, "click_clear_context": False},
    }
    return json.dumps(body, ensure_ascii=False)


def attempt(sess: Session, label: str, *, browser_ua: bool, sign: bool) -> str:
    raw = build()
    q = dict(params.common_params(sess))
    if browser_ua:
        q.pop("pc_version", None)
        q.pop("runtime_version", None)
        q.pop("runtime", None)
        q.pop("doubao_device_platform", None)
        q.pop("doubao_pc_version", None)
        q.pop("client_platform", None)
        q.pop("chromium_version", None)
        q.pop("fp", None)
        q["web_platform"] = "browser"
        q["os"] = "windows"
    headers = {"Content-Type": "application/json; encoding=utf-8", "Agw-Js-Conv": "str"}
    if browser_ua:
        headers.update({
            "User-Agent": BROWSER_UA,
            "Accept": "text/event-stream",
            "Accept-Language": "en-US,en;q=0.9",
            "Origin": params.BASE_URL,
            "Referer": params.BASE_URL + "/chat/",
        })
    if sign:
        with Signer() as s:
            sig = s.sign("/chat/completion?aid=" + params.AID, body=raw, method="POST",
                         ttwid=sess.cookies.get("ttwid", ""))
        for k, v in sig.headers.items():
            if k.lower() in ("x-bogus", "x-ms-stub"):
                headers[k] = v
            elif k.lower() == "referer" and not browser_ua:
                headers["Referer"] = v

    url = params.BASE_URL + "/chat/completion?" + "&".join("%s=%s" % (k, v)
                                                           for k, v in q.items())
    http = requests.Session()
    http.cookies.update(sess.cookies)
    resp = http.post(url, data=raw.encode(), headers=headers, timeout=90, stream=True)
    out = ""
    for obj in im.iter_frames(resp):
        d = im.decode(obj)
        if d.kind == "error":
            out = "ERROR %s %s" % (d.error_code, d.error_message[:80])
            break
        out += d.text
        if d.kind == "finish":
            out = "(ok) " + (out[:60] or "empty response")
            break
    resp.close()
    return "%s: %s" % (label, out[:110])


def main() -> int:
    sess = Session.load()
    print("cookies:", len(sess.cookies), "sessionid:", sess.has_login())
    print(attempt(sess, "client fingerprint + sign", browser_ua=False, sign=True))
    time.sleep(8)
    print(attempt(sess, "browser UA        + sign", browser_ua=True, sign=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
