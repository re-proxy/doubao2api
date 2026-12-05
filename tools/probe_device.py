"""Use the browser's REAL device identity from the exported cURL.

Every request we sent carried a random 19-digit device_id that we invented. The
exported cURL shows the browser uses a different, real one (device_id / web_id /
tea_uuid). If quota is metered per device, our invented device could be exhausted
while the account is perfectly fine in the browser.

    python tools/probe_device.py [path-to-url.txt]
"""

from __future__ import annotations

import json
import re
import sys
import time
import uuid
from pathlib import Path
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

from doubao_client import im_protocol as im  # noqa: E402
from doubao_client import params  # noqa: E402
from doubao_client.client import DoubaoClient  # noqa: E402
from doubao_client.session import Session  # noqa: E402

DEFAULT_CURL = Path(r"F:\Doubao_sandbox\url.txt")


def identity_from_curl(path: Path) -> dict[str, str]:
    """Pull device_id / web_id / tea_uuid / web_tab_id out of a pasted cURL."""
    text = path.read_text(encoding="utf-8", errors="replace")
    text = re.sub(r"\^(.)", r"\1", text)          # undo cmd escaping
    m = re.search(r"https?://[^\s\"'^]+", text)
    if not m:
        return {}
    q = parse_qs(urlparse(m.group(0)).query)
    keep = ("device_id", "web_id", "tea_uuid", "web_tab_id", "pc_version",
            "version_code", "aid", "web_platform", "os")
    return {k: q[k][0] for k in keep if k in q}


def send(cli: DoubaoClient, ident: dict[str, str], label: str) -> None:
    now = int(time.time() * 1000)
    body = {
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
    }
    raw = json.dumps(body, ensure_ascii=False)

    # build the query from the browser's own identity
    q = {k: str(v) for k, v in params.common_params(cli.session).items()}
    q.pop("real_aid", None)
    for k in ("device_id", "web_id", "tea_uuid", "web_tab_id", "pc_version",
              "version_code", "web_platform", "os"):
        if ident.get(k):
            q[k] = ident[k]

    headers = {"Content-Type": "application/json; encoding=utf-8", "Agw-Js-Conv": "str"}
    with_sign = "/chat/completion?" + "&".join("%s=%s" % (k, v) for k, v in q.items())
    try:
        from doubao_client.signer import Signer
        with Signer() as s:
            sig = s.sign(with_sign, body=raw, method="POST",
                         ttwid=cli.session.cookies.get("ttwid", ""))
        for k, v in sig.headers.items():
            if k.lower() in ("x-bogus", "x-ms-stub"):
                headers[k] = v
    except Exception as e:
        print("  sign failed:", e)

    url = params.BASE_URL + "/chat/completion?" + "&".join("%s=%s" % (k, v)
                                                           for k, v in q.items())
    resp = cli.http.post(url, data=raw.encode(), headers=headers, timeout=90, stream=True)
    out, err = "", ""
    for obj in im.iter_frames(resp):
        d = im.decode(obj)
        if d.kind == "error":
            err = "%s %s" % (d.error_code, d.error_message[:60])
            break
        out += d.text
        if d.kind == "finish":
            break
    resp.close()
    print("%-30s -> %s" % (label, ("ERROR " + err) if err else ("OK: " + (out[:60] or "empty"))))


def main() -> int:
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_CURL
    ident = identity_from_curl(path)
    print("identity from cURL:", json.dumps(ident, ensure_ascii=False)[:260])

    cli = DoubaoClient(Session.load())
    cli.bootstrap()

    print("\n[A] our random device_id")
    send(cli, {}, "invented device")

    time.sleep(12)
    print("[B] browser device_id / web_id / tea_uuid")
    send(cli, ident, "browser identity")

    cli.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
