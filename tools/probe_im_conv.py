"""Ask the server for a conversation's state, the way the client does.

The client calls `getUplinkConversation()` before every turn and feeds the result
into client_meta. We skipped that, and the model then had no history.

    python tools/probe_im_conv.py <conversation_id>
"""

from __future__ import annotations

import json
import sys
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


def main() -> int:
    if len(sys.argv) < 2:
        print("usage: probe_im_conv.py <conversation_id>")
        return 2
    conv = sys.argv[1]
    cli = DoubaoClient(Session.load())
    cli.bootstrap()

    # uplink envelope is shared: {cmd, uplink_body:{<key>: payload}, sequence_id, channel, version}
    cases = [
        ("/im/conversation/info", "get_conv_info_uplink_body", {"conversation_id": conv}),
        ("/im/conversation/info", "get_conv_info_uplink_body",
         {"conversation_id": conv, "bot_id": im.DEFAULT_BOT_ID}),
        ("/im/conversation/main", "get_conv_main_uplink_body", {"conversation_id": conv}),
    ]
    for path, key, payload in cases:
        body = {"cmd": 0, "uplink_body": {key: payload},
                "sequence_id": uuid.uuid4().hex, "channel": 2, "version": "1"}
        raw = json.dumps(body, ensure_ascii=False)
        url, headers = cli._signed(path, raw)
        headers.update({"Content-Type": "application/json; encoding=utf-8",
                        "Agw-Js-Conv": "str"})
        try:
            r = cli.http.post(url, data=raw.encode(), headers=headers, timeout=40)
        except Exception as e:
            print("%-26s EXC %s" % (path, e))
            continue
        print("%-26s %s  %s" % (path, r.status_code, (r.text or "")[:300].replace("\n", " ")))
    cli.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
