"""Inspect /im/conversation/info fields that belong in client_meta."""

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

from doubao_client.client import DoubaoClient  # noqa: E402
from doubao_client.session import Session  # noqa: E402


def main() -> int:
    if len(sys.argv) < 2:
        print("usage: probe_im_conv_fields.py <conversation_id>")
        return 2
    conv = sys.argv[1]
    cli = DoubaoClient(Session.load())
    cli.bootstrap()
    body = {"cmd": 0,
            "uplink_body": {"get_conv_info_uplink_body": {"conversation_id": conv}},
            "sequence_id": uuid.uuid4().hex, "channel": 2, "version": "1"}
    raw = json.dumps(body, ensure_ascii=False)
    url, headers = cli._signed("/im/conversation/info", raw)
    headers.update({"Content-Type": "application/json; encoding=utf-8",
                    "Agw-Js-Conv": "str"})
    r = cli.http.post(url, data=raw.encode(), headers=headers, timeout=40)
    payload = r.json()
    down = (payload.get("downlink_body") or {})
    keys = sorted(down)
    print("downlink_body keys:", keys)
    node = down.get("get_conv_info_downlink_body") or {}
    print("node keys:", sorted(node))
    info = node.get("conversation_info") or {}
    print("conversation_info keys:", sorted(info))
    for k in ("conversation_id", "conversation_type", "bot_id", "last_section_id",
              "message_index", "last_message_index", "read_conv_version",
              "section_id", "name"):
        if k in info:
            print("  %-20s %r" % (k, info[k]))
    cli.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
