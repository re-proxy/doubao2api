"""Do the whole thing: log in with a real browser, save the jar, prove it generates.

This is the flow I had only ever described in prose. It now runs it end to end:

  1. open Chrome, wait for a human to log in
  2. capture the jar exactly as the browser holds it (httpOnly cookies included)
  3. save it through Session.save, the same path --cookies/--import-blob use
  4. immediately make a generation call to prove the jar is a working session

    python tools/login_and_verify.py
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

URL = "https://www.doubao.com/chat/"


def main() -> int:
    from playwright.sync_api import sync_playwright

    from doubao_client.browser_login import STEALTH_INIT, detect_channel
    from doubao_client.client import DoubaoClient
    from doubao_client.session import Session

    channel = detect_channel()
    print("[1] 启动浏览器（%s）" % (channel or "bundled"))

    with sync_playwright() as pw:
        launch = {"headless": False}
        if channel:
            launch["channel"] = channel
        browser = pw.chromium.launch(**launch)
        ctx = browser.new_context(locale="zh-CN", timezone_id="Asia/Shanghai",
                                  viewport={"width": 1280, "height": 860})
        ctx.add_init_script(STEALTH_INIT)
        page = ctx.new_page()
        page.goto(URL, wait_until="domcontentloaded", timeout=60_000)
        print("[2] 页面已打开，请在窗口里登录（最多 300 秒）")

        deadline = time.time() + 300
        jar: dict[str, str] = {}
        while time.time() < deadline:
            cookies = [c for c in ctx.cookies() if "doubao.com" in (c.get("domain") or "")]
            if any(c["name"] == "sessionid" for c in cookies):
                jar = {c["name"]: c["value"] for c in cookies}
                break
            if page.is_closed():
                print("    窗口被关闭")
                break
            time.sleep(2)

        browser.close()

    if not jar.get("sessionid"):
        print("[3] 没有拿到 sessionid")
        return 1

    print("[3] 抓到 %d 个 cookie（含 httpOnly），sessionid 长度 %d"
          % (len(jar), len(jar["sessionid"])))

    session = Session()
    session.cookies.update(jar)
    session.device_id = jar.get("passport_web_did", "")
    path = session.save()
    print("[4] 已保存到 %s" % path)

    print("[5] 立刻验证能否生成…")
    client = DoubaoClient(session)
    text = ""
    conv = ""
    try:
        for d in client.chat_stream("只回答两个字：收到"):
            text += getattr(d, "text", "") or ""
            conv = getattr(d, "conversation_id", "") or conv
    except Exception as e:
        print("    FAIL:", type(e).__name__, str(e)[:160])
        return 1

    print("    回复:", repr(text[:60]))
    print("    conversation:", conv)
    print("\nOK — 浏览器登录 -> 保存 -> 生成，全链路走通")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
