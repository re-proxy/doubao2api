"""Can the IM transport carry the conversation?

`/im/project/list` works right now with the same cookie, while every request to
`/chat/completion` is throttled. So test the other transport the client has:
the generic IM packet channel (cmd + uplink_body).

Goal: find a command that starts or reads a conversation, to see whether the IM
side is exempt from whatever throttles the completion side.

    python tools/probe_im_transport.py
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

from doubao_client.session import Session  # noqa: E402
from probe_bisect import CURL, browser_parts  # noqa: E402

BASE = "https://www.doubao.com"

# Command values, from the client's protobuf (improto.proto enum Command).
# PUT_CHAT=13, PULL_RECENT_CHATS=33 are the safest read/write pair to try.
CALLS = [
    ("PULL_RECENT_CHATS(33)", "/im/chat/pull_recent_chats",
     "pull_recent_chats_uplink_body", {"count": 10}),
    ("PULL_CHATS_BY_IDS(64)", "/im/chat/pull_chats_by_ids",
     "pull_chats_by_ids_uplink_body", {"chat_ids": []}),
    ("PULL_BOTS(38)", "/im/bot/pull_bots", "pull_bots_uplink_body", {"count": 10}),
]


def main() -> int:
    bheaders, bcookies, burl = browser_parts(CURL)
    sess = Session.load()
    merged = dict(sess.cookies)
    merged.update(bcookies)
    query = burl.split("?", 1)[1] if "?" in burl else ""
    headers = dict(bheaders)
    headers["Content-Type"] = "application/json"

    for label, path, key, body in CALLS:
        envelope = {"cmd": 0, "uplink_body": {key: body},
                    "sequence_id": uuid.uuid4().hex, "channel": 2, "version": "1"}
        url = BASE + path + ("?" + query if query else "")
        try:
            r = requests.post(url, headers=headers, cookies=merged,
                              data=json.dumps(envelope).encode(), timeout=40)
        except Exception as e:
            print("%-26s EXC %s" % (label, e))
            continue
        text = (r.text or "")[:260].replace("\n", " ")
        code = ""
        try:
            code = str(r.json().get("status_code", ""))
        except Exception:
            pass
        print("%-26s http=%s status_code=%s  %s" % (label, r.status_code, code, text))
        time.sleep(3)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
