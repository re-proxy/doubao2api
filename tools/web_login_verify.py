"""Log in with a real browser, keep the WEB credentials, prove generation works.

The audit showed the web API authenticates with user_token / flow_cur_user_sec_id,
not sessionid. So this captures everything the browser holds, then saves it and
calls /chat/completion for real.

    python tools/web_login_verify.py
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
# what the audit says the business requests actually carry
WANTED = ("user_token", "flow_cur_user_sec_id", "ttwid", "passport_csrf_token",
          "passport_csrf_token_default", "s_v_web_id", "sessionid")


def main() -> int:
    from playwright.sync_api import sync_playwright

    from doubao_client.browser_login import STEALTH_INIT, detect_channel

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

        print("[2] 请在窗口里登录（手机号 + 验证码），最多 300 秒")
        deadline = time.time() + 300
        jar: dict[str, str] = {}
        logged = False
        last_report = 0.0
        while time.time() < deadline:
            cookies = [c for c in ctx.cookies() if "doubao.com" in (c.get("domain") or "")]
            names = {c["name"] for c in cookies}
            # user_token appears ONLY after a real login. flow_cur_user_sec_id can
            # exist on an anonymous visit, so it must not be the trigger.
            if "user_token" in names:
                jar = {c["name"]: c["value"] for c in cookies}
                logged = True
                break

            now = time.time()
            if now - last_report >= 15:
                last_report = now
                try:
                    where = page.url[:60]
                except Exception:
                    where = "(closed)"
                print("      [%3.0fs] %d cookies, user_token 未出现, url=%s"
                      % (now - (deadline - 300), len(cookies), where))
            if page.is_closed():
                print("    窗口被关闭")
                break
            time.sleep(2)

        if not logged:
            cookies = [c for c in ctx.cookies() if "doubao.com" in (c.get("domain") or "")]
            print("[3] 300 秒内没有出现 user_token（当前 %d 个 cookie: %s）"
                  % (len(cookies), ", ".join(sorted(c["name"] for c in cookies)[:8])))
            print("    常见原因：没完成登录、验证码没提交、或页面停在别的步骤")
            browser.close()
            return 1

        jar = {c["name"]: c["value"] for c in cookies}

        print("[3] 抓到 %d 个 cookie" % len(jar))
        for name in WANTED:
            mark = "有" if jar.get(name) else "无"
            length = len(jar[name]) if jar.get(name) else 0
            print("      %-30s %s %s" % (name, mark, ("(%d)" % length) if length else ""))

        # write it out in the header form our importer accepts
        header = "; ".join("%s=%s" % (k, v) for k, v in jar.items())
        out = Path(__file__).resolve().parent.parent / ".browser_jar.txt"
        out.write_text(header, encoding="utf-8")
        print("[4] 已写到 %s（%d 字节）" % (out.name, len(header)))
        browser.close()

    # ---- verify through the real client path --------------------------- #
    print("[5] 通过 importer 载入并验证生成…")
    from doubao_client import auth
    from doubao_client.client import DoubaoClient
    from doubao_client.session import Session

    session = Session()
    session = auth.import_cookies(session, cookie_string=header)
    print("      has_login=%s  has_web_login=%s  cookies=%d"
          % (session.has_login(), session.has_web_login(), len(session.cookies)))

    client = DoubaoClient(session)
    text = ""
    conv = ""
    try:
        for d in client.chat_stream("只回答两个字：收到"):
            text += getattr(d, "text", "") or ""
            conv = getattr(d, "conversation_id", "") or conv
    except Exception as e:
        print("      生成失败:", type(e).__name__, str(e)[:140])
        print("\n      jar 已保存在 .browser_jar.txt，可手动重试")
        return 1

    print("      回复:", repr(text[:60]))
    print("      conversation:", conv)

    path = session.save()
    print("[6] 已保存到 %s" % path)
    print("\nOK — 浏览器登录 -> 网页凭据 -> 生成，全链路走通")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
