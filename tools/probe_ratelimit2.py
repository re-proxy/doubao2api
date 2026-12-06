"""Ask the server for the real rate-limit state, with correct cmd values.

Root cause of 712012002: the envelope's `cmd` must be the command number
(list_projects = 4605), not 0. The server dispatches on it and rejects the body
otherwise. Known numbers from the bundle: recent_conv=3200, conv info=1110,
break_stream=2240.

    python tools/probe_ratelimit2.py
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

import requests  # noqa: E402

from doubao_client.session import Session  # noqa: E402
from probe_bisect import CURL, browser_parts  # noqa: E402

BASE = "https://www.doubao.com"

# (label, path, cmd, uplink_key, payload)
CALLS = [
    ("recent_conv (3200)", "/im/chain/recent_conv", 3200,
     "pull_recent_conv_chain_uplink_body",
     {"limit": 5, "conv_version": 0, "filter": 0}),
    ("conv info (1110)", "/im/conversation/info", 1110,
     "get_conv_info_uplink_body", {"conversation_id": "38458596310568194"}),
    ("project list (4605)", "/im/project/list", 4605,
     "list_projects_uplink_body",
     {"limit": 5, "include_invisible_projects": False, "sort_type": 1,
      "group_conversation_filter_param": {"exclude_archive": True}}),
]


def main() -> int:
    bheaders, bcookies, burl = browser_parts(CURL)
    sess = Session.load()
    merged = dict(sess.cookies)
    merged.update(bcookies)
    query = burl.split("?", 1)[1] if "?" in burl else ""
    headers = dict(bheaders)
    # Do NOT flatten this to "application/json": the server dispatches the body
    # codec on the `encoding=` parameter and answers 712012002 不支持编码类型
    # when it is missing. The client sends "application/json; encoding=utf-8".
    orig_ct = headers.get("Content-Type") or headers.get("content-type") or ""
    headers["Content-Type"] = orig_ct if "encoding=" in orig_ct.lower() \
        else "application/json; encoding=utf-8"
    print("Content-Type:", headers["Content-Type"])

    for label, path, cmd, key, payload in CALLS:
        envelope = {"cmd": cmd, "uplink_body": {key: payload},
                    "sequence_id": str(uuid.uuid4()), "channel": 2, "version": "1"}
        url = BASE + path + ("?" + query if query else "")
        try:
            r = requests.post(url, headers=headers, cookies=merged,
                              data=json.dumps(envelope).encode(), timeout=40)
        except Exception as e:
            print("%-24s EXC %s" % (label, e))
            continue
        text = (r.text or "").replace("\n", " ")
        print("\n=== %s ===" % label)
        print(text[:800])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
