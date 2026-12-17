"""Fresh login, but wait until the page itself shows the logged-in state before saving.

Last attempt broke out as soon as user_token appeared, which can happen before the
login flow finishes. This waits until the "登录" entry disappears from the page,
then saves the jar and tests sending a message.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent.parent
JAR = ROOT / ".browser_jar.txt"
URL = "https://www.doubao.com/chat/"


def main() -> int:
    from playwright.sync_api import sync_playwright

    from doubao_client.browser_login import STEALTH_INIT, detect_channel

    channel = detect_channel() or ""
    with sync_playwright() as pw:
        launch = {"headless": False}
        if channel:
            launch["channel"] = channel
        print("[1] 启动浏览器（%s）" % (channel or "bundled"))
        browser = pw.chromium.launch(**launch)
        ctx = browser.new_context(locale="zh-CN", timezone_id="Asia/Shanghai",
                                  viewport={"width": 1400, "height": 900})
        ctx.add_init_script(STEALTH_INIT)
        page = ctx.new_page()
        page.goto(URL, wait_until="domcontentloaded", timeout=60_000)
        try:
            page.bring_to_front()
        except Exception:
            pass

        print("[2] 请在窗口里登录，完成后页面会自动离开登录页（最多 300 秒）")
        deadline = time.time() + 300
        ok = False
        last = ""
        while time.time() < deadline:
            try:
                state = page.evaluate("""() => {
                    const btn = [...document.querySelectorAll('button')]
                        .find(b => (b.innerText || '').trim() === '登录');
                    return {hasLoginBtn: !!btn, url: location.href.slice(0, 80),
                            tail: document.body.innerText.slice(-60)};
                }""")
            except Exception:
                state = None

            if state is not None:
                cookies = [c for c in ctx.cookies()
                           if "doubao.com" in (c.get("domain") or "")]
                names = {c["name"] for c in cookies}
                cur = "loginBtn=%s user_token=%s n=%d" % (
                    state["hasLoginBtn"], "user_token" in names, len(cookies))
                if cur != last:
                    print("   ", cur, "| url:", state["url"])
                    last = cur
                if not state["hasLoginBtn"] and "user_token" in names:
                    ok = True
                    break
            time.sleep(2)

        if not ok:
            print("[3] 没有等到登录完成")
            browser.close()
            return 1

        time.sleep(2)
        cookies = [c for c in ctx.cookies() if "doubao.com" in (c.get("domain") or "")]
        jar = {c["name"]: c["value"] for c in cookies}
        JAR.write_text("; ".join("%s=%s" % (k, v) for k, v in jar.items()), encoding="utf-8")
        print("[3] 已保存 %d 个 cookie（user_token=%s sessionid=%s）-> %s"
              % (len(jar), "user_token" in jar, "sessionid" in jar, JAR.name))

        info = None
        try:
            info = page.evaluate("""async () => {
                const r = await fetch('/passport/account/info/v2/', {headers:{accept:'application/json'}});
                return (await r.text()).slice(0, 220);
            }""")
        except Exception as e:
            info = "err " + str(e)[:80]
        print("[4] account/info:", str(info).replace("\n", " ")[:200])

        # wrap fetch, send message, capture response
        try:
            page.evaluate("""() => {
                window.__cap = [];
                const orig = window.fetch;
                window.fetch = function(...args) {
                    const p = orig.apply(this, args);
                    try {
                        const u = String(args[0]);
                        if (u.includes('/chat/completion')) {
                            p.then(r => r.clone().text()
                                .then(t => window.__cap.push({len: t.length, head: t.slice(0, 500)}))
                                .catch(()=>{})).catch(()=>{});
                        }
                    } catch (e) {}
                    return p;
                };
            }""")
        except Exception as e:
            print("wrap fetch failed:", str(e)[:80])

        page.keyboard.press("Escape")
        time.sleep(0.5)
        composer = None
        for sel in ("[contenteditable=true]", "textarea"):
            for el in page.query_selector_all(sel):
                if el.is_visible():
                    composer = el
                    break
            if composer:
                break

        if composer is not None:
            print("[5] 发消息测试")
            try:
                composer.click()
                page.keyboard.type("你好", delay=60)
                time.sleep(0.5)
                page.keyboard.press("Enter")
                time.sleep(12)
                caps = page.evaluate("() => window.__cap")
                for c in caps or []:
                    print("   ", json.dumps(c, ensure_ascii=False)[:600])
            except Exception as e:
                print("   send failed:", str(e)[:100])
        else:
            print("[5] 找不到输入框")

        try:
            tail = page.inner_text("body")[-200:].replace("\n", " ")
            print("[6] page tail:", tail[:200])
        except Exception:
            pass
        browser.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
