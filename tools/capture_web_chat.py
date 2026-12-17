"""Capture the browser's own /chat/completion call in full: URL, headers, body, response.

The previous run showed the web page DOES POST /chat/completion (it appeared at
+26s, after the page became ready). So we need its exact shape - and a response,
to confirm the browser's call works while ours gets 710022002.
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
OUT = ROOT / "reference" / "web_chat_capture.json"
URL = "https://www.doubao.com/chat/"


def main() -> int:
    from playwright.sync_api import sync_playwright

    from doubao_client.browser_login import STEALTH_INIT, detect_channel

    channel = detect_channel() or ""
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
            info = {"url": req.url, "method": req.method,
                    "headers": {}, "post_data": None}
            try:
                info["headers"] = dict(req.headers)
            except Exception:
                pass
            try:
                info["post_data"] = req.post_data
            except Exception:
                pass
            captured.append(info)

        def on_response(resp):
            if "/chat/completion" not in resp.url:
                return
            for c in reversed(captured):
                if c["url"] == resp.url:
                    c["status"] = resp.status
                    try:
                        c["resp_headers"] = dict(resp.headers)
                    except Exception:
                        pass
                    break

        ctx.on("request", on_request)
        ctx.on("response", on_response)

        page = ctx.new_page()
        page.goto(URL, wait_until="domcontentloaded", timeout=60_000)

        cookies = {c["name"]: c["value"] for c in ctx.cookies()
                   if "doubao.com" in (c.get("domain") or "")}
        if "user_token" not in cookies and "sessionid" not in cookies:
            print("[1] 请在窗口里登录（最多 180 秒）")
            deadline = time.time() + 180
            while time.time() < deadline:
                cookies = {c["name"]: c["value"] for c in ctx.cookies()
                           if "doubao.com" in (c.get("domain") or "")}
                if "user_token" in cookies or "sessionid" in cookies:
                    break
                time.sleep(2)
            page.goto(URL, wait_until="domcontentloaded", timeout=60_000)

        print("[2] 已登录，找输入框")
        composer = None
        deadline = time.time() + 40
        while time.time() < deadline and composer is None:
            for sel in ("[contenteditable=true]", "textarea"):
                try:
                    el = page.query_selector(sel)
                    if el and el.is_visible():
                        composer = el
                        print("    输入框:", sel)
                        break
                except Exception:
                    continue
            if composer is None:
                time.sleep(1)
        if composer is None:
            print("    找不到输入框")
            browser.close()
            return 1

        print("[3] 发送消息，等 35 秒")
        composer.click()
        page.keyboard.type("你好", delay=60)
        time.sleep(0.5)
        page.keyboard.press("Enter")
        boundary = time.time() + 45
        while time.time() < boundary and not captured:
            time.sleep(1)
        time.sleep(3)   # let the response event arrive

        print("[4] 捕获到 %d 个 /chat/completion 调用" % len(captured))
        browser.close()

    if not captured:
        print("没有捕获到 /chat/completion")
        return 1

    req = captured[0]
    print("\n== REQUEST ==")
    print("method :", req["method"])
    print("url    :", req["url"][:300])

    q = req["url"].split("?", 1)[1] if "?" in req["url"] else ""
    print("\nquery params:")
    for part in q.split("&"):
        if part:
            k, _, v = part.partition("=")
            print("  %-26s %s" % (k, v[:60]))

    print("\nheaders (cookie omitted):")
    for k, v in sorted(req["headers"].items()):
        if k.lower() == "cookie":
            continue
        print("  %-30s %s" % (k, str(v)[:80]))

    cookie_names = [p.split("=", 1)[0].strip()
                    for p in req["headers"].get("cookie", "").split(";") if "=" in p]
    print("\ncookie names:", ", ".join(cookie_names) or "(none)")

    print("\npost_data (first 1500 chars):")
    print(" ", (req.get("post_data") or "")[:1500])

    print("\nstatus:", req.get("status"), "| response headers:",
          json.dumps(req.get("resp_headers", {}), ensure_ascii=False)[:260])

    OUT.write_text(json.dumps(captured, ensure_ascii=False, indent=1)[:2_000_000],
                   encoding="utf-8")
    print("\nwritten ->", OUT.name)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
