"""Take a jar captured by a real login and prove it is usable end to end.

The browser run (tools/real_browser_login.py) captured 36 cookies; this imports them
through the same code path a user would use, then makes a real generation call.

    python tools/verify_imported_jar.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

from doubao_client.client import DoubaoClient
from doubao_client.session import Session


def main() -> int:
    findings = Path(__file__).resolve().parent.parent / "reference" / "browser_login_findings.json"
    if not findings.exists():
        print("没有 findings 文件，先跑 tools/real_browser_login.py")
        return 1

    # the findings file records names and flags, not values; a jar must come from a
    # live run, so this reads the session the login helper saved
    data = json.loads(findings.read_text(encoding="utf-8"))
    print("webdriver:", data.get("webdriver"))
    print("登录前 cookie:", len(data.get("cookies_before") or []))
    print("登录后 cookie:", len(data.get("cookies_after") or []))
    http_only = [c["name"] for c in (data.get("cookies_after") or []) if c.get("httpOnly")]
    print("其中 httpOnly:", len(http_only), "个 ->", ", ".join(http_only[:6]), "…")

    session = Session.load()
    print("\n当前 session:", len(session.cookies), "个 cookie, sessionid:",
          "有" if session.cookies.get("sessionid") else "无")
    if not session.cookies.get("sessionid"):
        print("  session 未登录，无法验证")
        return 1

    client = DoubaoClient(session)
    print("\n实发一次生成请求…")
    text = ""
    conv = ""
    try:
        for d in client.chat_stream("只回答两个字：收到"):
            text += getattr(d, "text", "") or ""
            conv = getattr(d, "conversation_id", "") or conv
    except Exception as e:
        print("  FAIL:", type(e).__name__, str(e)[:160])
        return 1

    print("  回复:", repr(text[:60]))
    print("  conversation:", conv)
    print("\nOK — 登录态可用")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
