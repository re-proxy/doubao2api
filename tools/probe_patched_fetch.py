"""Does the page's patched fetch add a_bogus automatically?

Call fetch('/chat/completion?aid=...') from inside the page (without a_bogus) and
observe the actual outgoing URL via Playwright's request event.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from doubao_client.browser_login import STEALTH_INIT, detect_channel

ROOT = Path(__file__).resolve().parent.parent
JAR = ROOT / ".browser_jar.txt"


def main() -> int:
    from playwright.sync_api import sync_playwright

    cookies = []
    for part in JAR.read_text(encoding="utf-8").strip().split(";"):
        if "=" in part:
            k, v = part.split("=", 1)
            cookies.append({"name": k.strip(), "value": v.strip(),
                            "domain": ".doubao.com", "path": "/"})

    channel = detect_channel() or ""
    seen = []

    with sync_playwright() as pw:
        launch = {"headless": False}
        if channel:
            launch["channel"] = channel
        browser = pw.chromium.launch(**launch)
        ctx = browser.new_context(locale="zh-CN", timezone_id="Asia/Shanghai")
        ctx.add_init_script(STEALTH_INIT)
        ctx.add_cookies(cookies)

        def on_req(req):
            if "/chat/completion" in req.url:
                seen.append(req.url)
        ctx.on("request", on_req)

        page = ctx.new_page()
        page.goto("https://www.doubao.com/chat/", wait_until="domcontentloaded",
                  timeout=60_000)
        time.sleep(5)

        # call fetch from page context with minimal URL, no a_bogus
        body = {"messages": [{"content_block": [{"block_type": 10000,
                 "content": {"text_block": {"text": "hi"}}}], "message_status": 0}]}
        try:
            page.evaluate("""async (b) => {
                try {
                    const r = await fetch('/chat/completion?aid=497858', {method:'POST',
                        headers: {'content-type':'application/json'},
                        body: JSON.stringify(b)});
                    window.__probe = {status: r.status, len: (await r.text()).length};
                } catch (e) { window.__probe = {err: String(e)}; }
            }""", body)
        except Exception as e:
            print("evaluate error:", e)
        time.sleep(3)
        print("window.__probe:", page.evaluate("() => window.__probe"))

        browser.close()

    print("observed request URLs (%d):" % len(seen))
    for u in seen[:3]:
        print(" ", u[:500])

    if seen:
        print("\na_bogus in final URL:", "a_bogus" in seen[0])
        print("msToken in final URL:", "msToken" in seen[0])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
