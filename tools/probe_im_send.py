"""The send stops at /im/message/send_rate_limit. Ask it directly what it wants.

Captured: after pressing Enter the page POSTs exactly one IM packet,

    POST /im/message/send_rate_limit  cmd=2260
    {"cmd":2260,"uplink_body":{"check_message_send_rate_limit_uplink_body":{}},
     "sequence_id":"...","channel":2,"version":"1"}

and nothing else follows - no generation request. So either the rate-limit check
refused, or the flow needs a step we are not seeing.

Call that endpoint ourselves using the captured web credentials and read the answer.
If it says "ok", the next packet in the flow is what we need to find.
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

BASE = "https://www.doubao.com"
JAR_FILE = Path(__file__).resolve().parent.parent / ".browser_jar.txt"


def load_jar() -> dict[str, str]:
    if JAR_FILE.exists():
        raw = JAR_FILE.read_text(encoding="utf-8").strip()
        return dict(p.split("=", 1) for p in raw.split(";") if "=" in p)
    return dict(Session.load().cookies)


def main() -> int:
    jar = load_jar()
    print("jar: %d cookies | user_token=%s" % (len(jar), "user_token" in jar))

    headers = {
        "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                       "(KHTML, like Gecko) Chrome/147.0.0.0 Safari/537.36"),
        "Content-Type": "application/json; encoding=utf-8",
        "Accept": "*/*",
        "Referer": BASE + "/chat/",
        "Origin": BASE,
    }
    params = {"version_code": "20800", "language": "zh", "device_platform": "web",
              "aid": "497858", "real_aid": "497858"}

    # exactly the packet the page sent
    body = {
        "cmd": 2260,
        "uplink_body": {"check_message_send_rate_limit_uplink_body": {}},
        "sequence_id": str(uuid.uuid4()),
        "channel": 2,
        "version": "1",
    }
    print("\n[1] POST /im/message/send_rate_limit")
    try:
        r = requests.post(BASE + "/im/message/send_rate_limit", params=params,
                          json=body, headers=headers, cookies=jar, timeout=40)
        print("    HTTP", r.status_code)
        text = (r.text or "").replace("\n", " ")
        print("    body:", text[:400])
    except Exception as e:
        print("    EXC", e)

    # and the generation endpoint, with the same jar, for comparison
    print("\n[2] POST /chat/completion（同一 jar）")
    from doubao_client import im_protocol as im

    try:
        r2 = requests.post(BASE + "/chat/completion", params=params,
                           json=im.chat_body("你好"), headers=headers,
                           cookies=jar, timeout=60)
        text2 = (r2.text or "").replace("\n", " ")
        print("    HTTP", r2.status_code, "| body:", text2[:300])
    except Exception as e:
        print("    EXC", e)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
