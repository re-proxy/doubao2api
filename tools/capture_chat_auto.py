"""Capture the browser's own /chat/completion call, with the message sent by script.

Waiting for a human to type is unreliable. This drives the page: find the composer,
type, press Enter, and capture whatever request the page makes. If the composer
cannot be found by the known selectors, it dumps the candidate elements so the next
attempt can use the right one.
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
OUT = ROOT / "reference" / "browser_chat_request.json"
URL = "https://www.doubao.com/chat/"

COMPOSER_SELECTORS = [
    "textarea",
    "[contenteditable=true]",
    "[data-testid=chat_input_input]",
    ".semi-input-textarea",
    "[role=textbox]",
]


def main() -> int:
    from playwright.sync_api import sync_playwright

    from doubao_client.browser_login import STEALTH_INIT, detect_channel

    channel = detect_channel()
    captured: list[dict] = []

    with sync_playwright() as pw:
        launch = {"headless": False}
        if channel:
            launch["channel"] = channel
        browser = pw.chromium.launch(**launch)
        ctx = browser.new_context(locale="zh-CN", timezone_id="Asia/Shanghai",
                                  viewport={"width": 1400, "height": 900})
        ctx.add_init_script(STEALTH_INIT)

        def on_request(req):
            if "/chat/completion" not in req.url:
                return
            info = {"method": req.method, "url": req.url}
            try:
                info["headers"] = req.all_headers()
            except Exception:
                info["headers"] = {}
            try:
                info["post_data"] = req.post_data
            except Exception:
                info["post_data"] = None
            captured.append(info)

        ctx.on("request", on_request)
        page = ctx.new_page()
        page.goto(URL, wait_until="domcontentloaded", timeout=60_000)

        # if not logged in, ask once
        cookies = {c["name"]: c["value"] for c in ctx.cookies()
                   if "doubao.com" in (c.get("domain") or "")}
        if "user_token" not in cookies:
            print("[1] 未登录，请在窗口里登录后再回来（最多 240 秒）")
            deadline = time.time() + 240
            while time.time() < deadline:
                cookies = {c["name"]: c["value"] for c in ctx.cookies()
                           if "doubao.com" in (c.get("domain") or "")}
                if "user_token" in cookies:
                    break
                time.sleep(2)
            if "user_token" not in cookies:
                print("    仍未登录，退出")
                browser.close()
                return 1
            page.goto(URL, wait_until="domcontentloaded", timeout=60_000)

        print("[2] 已登录，寻找输入框")
        deadline = time.time() + 30
        composer = None
        while time.time() < deadline and composer is None:
            for sel in COMPOSER_SELECTORS:
                try:
                    el = page.query_selector(sel)
                    if el and el.is_visible():
                        composer = el
                        print("    找到:", sel)
                        break
                except Exception:
                    continue
            if composer is None:
                time.sleep(1)

        if composer is None:
            print("    没找到输入框，把候选元素打出来：")
            info = page.evaluate("""() => {
                const out = [];
                document.querySelectorAll('textarea,[contenteditable],input').forEach(e => {
                    out.push({tag: e.tagName, cls: (e.className||'').toString().slice(0,60),
                              id: e.id||'', ce: e.isContentEditable});
                });
                return out.slice(0, 12);
            }""")
            print(json.dumps(info, ensure_ascii=False, indent=1))
            browser.close()
            return 1

        print("[3] 输入并发送")
        try:
            composer.click()
            composer.type("你好", delay=60)
            page.keyboard.press("Enter")
        except Exception as e:
            print("    输入失败:", e)

        print("[4] 等待请求被捕获（最多 90 秒）")
        deadline = time.time() + 90
        while time.time() < deadline and not captured:
            time.sleep(1)

        browser.close()

    if not captured:
        print("[5] 没捕获到 /chat/completion")
        return 1

    req = captured[0]
    print("[5] 捕获到 %d 次" % len(captured))
    print("     url:", req["url"][:130])

    query = req["url"].split("?", 1)[1] if "?" in req["url"] else ""
    print("\n[6] query 参数：")
    for part in query.split("&"):
        if part:
            print("      ", part[:110])

    print("\n[7] 请求头（不含 cookie）：")
    for k, v in sorted(req["headers"].items()):
        if k.lower() == "cookie":
            continue
        print("      %-30s %s" % (k, str(v)[:64]))

    cookie_names = [p.split("=", 1)[0].strip()
                    for p in req["headers"].get("cookie", "").split(";") if "=" in p]
    print("\n[8] 该请求带的 cookie 名：", ", ".join(cookie_names) or "(none)")
    print("\n[9] 请求体前 600 字：")
    print("      ", (req.get("post_data") or "(none)")[:600])

    OUT.write_text(json.dumps({
        "url": req["url"],
        "method": req["method"],
        "headers": {k: v for k, v in req["headers"].items() if k.lower() != "cookie"},
        "cookie_names": cookie_names,
        "post_data": req.get("post_data"),
    }, ensure_ascii=False, indent=1), encoding="utf-8")
    print("\n[10] 写入 %s" % OUT.name)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
