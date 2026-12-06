"""Ask the server about the send-rate limit directly.

The bundle registers `/im/message/send_rate_limit`
(cmd = CHECK_MESSAGE_SEND_RATE_LIMIT), which is the server's own answer to
"may I send, and when can I again". That is strictly better than guessing while
every completion request returns 710022004.

Also reads the recent-conversation chain (`/im/chain/recent_conv`, cmd 3200), the
same call the exported cURL made, to confirm the session still works.

    python tools/probe_ratelimit.py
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

CALLS = [
    ("recent_conv chain (3200)", "/im/chain/recent_conv",
     "pull_recent_conv_chain_uplink_body",
     {"limit": 5, "conv_version": 0, "filter": 0}),
    ("conversation count", "/im/conversation/count",
     "conversation_count_uplink_body", {}),
    ("send_rate_limit", "/im/message/send_rate_limit",
     "check_message_send_rate_limit_uplink_body",
     {"scene": 0, "conversation_id": ""}),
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
        text = (r.text or "").replace("\n", " ")
        print("\n=== %s ===" % label)
        print("http=%s  body=%s" % (r.status_code, text[:700]))
        time.sleep(4)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
