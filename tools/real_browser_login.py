"""Actually walk the browser login flow, logging every step — no assumptions.

Every previous description of "copy the cookie" was written from imagination. This
script performs the real sequence against doubao.com and records what is actually
observable at each stage:

  1. open the page with a real Chrome
  2. record navigator.webdriver and the cookies BEFORE login
  3. wait for the user to log in, polling cookies and the page state
  4. after login, dump every cookie with its flags (httpOnly / secure / sameSite)
  5. try the three extraction routes we documented and report which actually work:
       a) document.cookie
       b) written-only cookies (httpOnly) -> visible via CDP but not to JS
       c) building a Cookie header from the context jar
  6. verify the resulting jar against /passport/account/info/v2/

Run it with a visible window and log in when prompted.

    python tools/real_browser_login.py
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

LOG = Path(__file__).resolve().parent.parent / "reference" / "browser_login_findings.json"
URL = "https://www.doubao.com/chat/"
STEP = {"n": 0}


def step(msg: str) -> None:
    STEP["n"] += 1
    print("[%02d] %s" % (STEP["n"], msg), flush=True)


def main() -> int:
    from playwright.sync_api import sync_playwright

    from doubao_client.browser_login import STEALTH_INIT, detect_channel

    findings: dict = {"url": URL, "channel": detect_channel(), "steps": []}

    with sync_playwright() as pw:
        launch = {"headless": False}
        if findings["channel"]:
            launch["channel"] = findings["channel"]
        step("启动浏览器 channel=%s headless=False" % (findings["channel"] or "bundled"))
        browser = pw.chromium.launch(**launch)

        ctx = browser.new_context(locale="zh-CN", timezone_id="Asia/Shanghai",
                                  viewport={"width": 1280, "height": 860})
        ctx.add_init_script(STEALTH_INIT)
        page = ctx.new_page()

        step("打开 %s" % URL)
        page.goto(URL, wait_until="domcontentloaded", timeout=60_000)

        wd = page.evaluate("() => navigator.webdriver")
        before = [c for c in ctx.cookies() if "doubao.com" in (c.get("domain") or "")]
        step("webdriver=%s, 登录前 cookie %d 个: %s"
             % (wd, len(before), ", ".join(c["name"] for c in before)))
        findings["webdriver"] = wd
        findings["cookies_before"] = [c["name"] for c in before]

        step("请在窗口里登录（手机号 + 验证码），最多等 300 秒")
        deadline = time.time() + 300
        logged_in = False
        while time.time() < deadline:
            cookies = [c for c in ctx.cookies() if "doubao.com" in (c.get("domain") or "")]
            names = {c["name"] for c in cookies}
            if "sessionid" in names:
                logged_in = True
                break
            if page.is_closed():
                step("窗口被关闭")
                break
            # show progress every 15s
            if int(time.time()) % 15 == 0:
                step("  … 当前 %d 个 cookie, 无 sessionid, url=%s"
                     % (len(cookies), page.url[:50]))
            time.sleep(2)

        if not logged_in:
            step("超时：没有拿到 sessionid")
            findings["result"] = "timeout"
            LOG.write_text(json.dumps(findings, ensure_ascii=False, indent=1), encoding="utf-8")
            browser.close()
            return 1

        step("检测到 sessionid，登录成功")
        after = [c for c in ctx.cookies() if "doubao.com" in (c.get("domain") or "")]
        step("登录后 cookie %d 个" % len(after))

        # full flags — this is what the "copy the cookie" advice never mentioned
        detail = []
        for c in after:
            detail.append({
                "name": c["name"],
                "httpOnly": c.get("httpOnly"),
                "secure": c.get("secure"),
                "sameSite": c.get("sameSite"),
                "domain": c.get("domain"),
                "len": len(c.get("value") or ""),
            })
        findings["cookies_after"] = detail
        http_only = [d["name"] for d in detail if d["httpOnly"]]
        step("httpOnly 的 cookie（document.cookie 看不到）: %s" % ", ".join(http_only))

        # route a: document.cookie
        try:
            doc_cookie = page.evaluate("() => document.cookie")
            visible = {p.split("=", 1)[0].strip() for p in doc_cookie.split(";") if "=" in p}
            step("document.cookie 能看到 %d 个: %s" % (len(visible), ", ".join(sorted(visible))))
            findings["document_cookie_names"] = sorted(visible)
            findings["sessionid_in_document_cookie"] = "sessionid" in visible
        except Exception as e:
            step("读取 document.cookie 失败: %s" % e)

        # route c: the jar, which is what our importer actually needs
        jar = {c["name"]: c["value"] for c in after}
        findings["jar_size"] = len(jar)
        step("从浏览器上下文取到 %d 个 cookie（含 httpOnly）" % len(jar))

        # verify the jar really is a session
        step("用这个 jar 请求 /passport/account/info/v2/ 验证")
        probe = ctx.new_page()
        try:
            resp = probe.goto("https://www.doubao.com/passport/account/info/v2/",
                              wait_until="domcontentloaded", timeout=30_000)
            body = probe.evaluate("() => document.body.innerText")
            step("  HTTP %s, body 前 120 字: %s"
                 % (resp.status if resp else "?", body[:120].replace("\n", " ")))
            findings["account_probe"] = body[:300]
        except Exception as e:
            step("  验证失败: %s" % e)
        finally:
            probe.close()

        LOG.write_text(json.dumps(findings, ensure_ascii=False, indent=1), encoding="utf-8")
        step("结果已写入 %s" % LOG.name)

        # keep the window open briefly so the user can see it worked
        time.sleep(3)
        browser.close()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
