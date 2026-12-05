"""Print exactly what we send, next to what the browser sends.

Every request of ours gets the same 710022004 while the account works in the
browser — same IP, same cookies. So the difference must be visible in the request
itself. Dump ours in full (values truncated) and the browser's for comparison.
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

CURL = Path(r"F:\Doubao_sandbox\url.txt")


def short(v: str, keep: int = 14) -> str:
    v = str(v)
    return v if len(v) <= keep * 2 else v[:keep] + "…(%d)" % len(v)


def main() -> int:
    # ---- what the browser sent -------------------------------------------
    text = re.sub(r"\^(.)", r"\1", CURL.read_text(encoding="utf-8", errors="replace"))
    m = re.search(r"https?://[^\s\"'^]+", text)
    if m:
        u = urlparse(m.group(0))
        print("browser path:", u.path)
        bq = parse_qs(u.query)
        print("browser query params (%d):" % len(bq))
        for k in sorted(bq):
            print("   %-24s %s" % (k, short(bq[k][0])))
    bcookie = re.search(r"-H\s+[\"']cookie:\s*([^\"']*)[\"']", text, re.I)
    bcookies = {}
    if bcookie:
        for part in bcookie.group(1).split(";"):
            if "=" in part:
                k, v = part.split("=", 1)
                bcookies[k.strip()] = v.strip()

    # ---- what we send ----------------------------------------------------
    sess = Session.load()
    cli = DoubaoClient(sess)
    raw = json.dumps({
        "client_meta": {"local_conversation_id": "x", "conversation_id": "",
                        "bot_id": im.DEFAULT_BOT_ID, "last_section_id": "",
                        "last_message_index": 0, "local_permissions": []},
        "messages": [{"local_message_id": "x", "content_block": [
            {"block_type": 10000, "content": {"text_block": {"text": "在吗？"}}}],
            "message_status": 1}],
        "option": {"create_time_ms": int(time.time() * 1000), "need_deep_think": 0,
                   "need_create_conversation": True, "unique_key": uuid.uuid4().hex,
                   "start_seq": 0, "scene_type": 0},
    }, ensure_ascii=False)
    url, headers = cli._signed("/chat/completion", raw)
    url = url.replace("?", "?tz_name=Asia%2FShanghai&", 1)
    oq = parse_qs(urlparse(url).query)

    print("\nour query params (%d):" % len(oq))
    for k in sorted(oq):
        print("   %-24s %s" % (k, short(oq[k][0])))

    only_browser = sorted(set(bq) - set(oq))
    only_ours = sorted(set(oq) - set(bq))
    print("\nonly in browser :", ", ".join(only_browser) or "(none)")
    print("only in ours    :", ", ".join(only_ours) or "(none)")
    print("\nvalues that differ:")
    for k in sorted(set(bq) & set(oq)):
        if bq[k][0] != oq[k][0]:
            print("   %-22s browser=%-20s ours=%s"
                  % (k, short(bq[k][0], 10), short(oq[k][0], 10)))

    print("\nour header names:", ", ".join(sorted(headers)) or "(none)")

    print("\ncookies: ours=%d browser=%d" % (len(sess.cookies), len(bcookies)))
    print("  only in browser:", ", ".join(sorted(set(bcookies) - set(sess.cookies))) or "(none)")
    print("  only in ours   :", ", ".join(sorted(set(sess.cookies) - set(bcookies))) or "(none)")
    print("  differ         :", ", ".join(sorted(k for k in set(bcookies) & set(sess.cookies)
                                                  if bcookies[k] != sess.cookies[k])) or "(none)")
    print("\n  msToken in ours:", "yes" if sess.cookies.get("msToken") else "NO")
    print("  msToken in brws:", "yes" if bcookies.get("msToken") else "NO")
    cli.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
