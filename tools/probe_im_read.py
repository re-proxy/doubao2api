"""Read a real conversation's message history over the IM transport.

This proves the IM channel works end-to-end (it is not throttled), and gives us
real multi-turn samples from the server instead of our own synthesis.

    python tools/probe_im_read.py [conversation_id]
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
DEFAULT_CONV = "38458596310568194"


def call(headers, cookies, query, path: str, cmd: int, key: str, payload: dict) -> dict:
    envelope = {"cmd": cmd, "uplink_body": {key: payload},
                "sequence_id": str(uuid.uuid4()), "channel": 2, "version": "1"}
    url = BASE + path + ("?" + query if query else "")
    r = requests.post(url, headers=headers, cookies=cookies,
                      data=json.dumps(envelope).encode(), timeout=40)
    try:
        return r.json()
    except Exception:
        return {"_raw": (r.text or "")[:300]}


def main() -> int:
    conv = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_CONV
    bheaders, bcookies, burl = browser_parts(CURL)
    sess = Session.load()
    merged = dict(sess.cookies)
    merged.update(bcookies)
    query = burl.split("?", 1)[1] if "?" in burl else ""
    headers = dict(bheaders)
    ct = headers.get("Content-Type") or ""
    headers["Content-Type"] = ct if "encoding=" in ct.lower() else \
        "application/json; encoding=utf-8"

    # conversation info first: gives us the ids a chain read needs
    info = call(headers, merged, query, "/im/conversation/info", 1110,
                "get_conv_info_uplink_body", {"conversation_id": conv})
    node = ((info.get("downlink_body") or {}).get("get_conv_info_downlink_body") or {})
    ci = node.get("conversation_info") or {}
    print("conversation:", ci.get("name"), "| id:", ci.get("conversation_id"))
    msgs = ci.get("messages") or []
    print("inline messages in info:", len(msgs))
    for m in msgs[:6]:
        print("  idx=%-3s type=%-6s content=%s"
              % (m.get("index"), m.get("content_type"),
                 str(m.get("content"))[:70]))

    # try the chain endpoint for the full history
    for label, payload in (
        ("by conv id", {"conversation_id": conv, "limit": 20}),
        ("with indexes", {"conversation_id": conv, "limit": 20,
                          "start_index": 0, "end_index": 20}),
    ):
        res = call(headers, merged, query, "/im/chain/single", 3100,
                   "pull_singe_chain_uplink_body", payload)
        code = res.get("status_code")
        print("\n/chain/single [%s] -> status=%s %s"
              % (label, code, res.get("status_desc", "")))
        if code == 0:
            body = res.get("downlink_body") or {}
            text = json.dumps(body, ensure_ascii=False)
            print("  keys:", list(body))
            print("  sample:", text[:400])
            return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
