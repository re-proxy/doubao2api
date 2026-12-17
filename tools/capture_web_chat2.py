"""Capture the web /chat/completion request using the saved web jar (no manual login).

Inject the cookies we captured earlier (.browser_jar.txt) into a fresh context so the
page starts logged-in if the session is still valid. Then send a message and record
the full request (URL, query, headers, body) and the response status.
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
OUT = ROOT / "reference" / "web_chat_request_full.json"


def parse_jar(raw: str) -> list[dict]:
    cookies = []
    for part in raw.strip().split(";"):
        if "=" not in part:
            continue
        k, v = part.split("=", 1)
        k, v = k.strip(), v.strip()
        if not k:
            continue
        cookies.append({"name": k, "value": v, "domain": ".doubao.com", "path": "/"})
    return cookies


def main() -> int:
    from playwright.sync_api import sync_playwright

    from doubao_client.browser_login import STEALTH_INIT, detect_channel

    cookies = parse_jar(JAR.read_text(encoding="utf-8"))
    print("jar cookies:", len(cookies), "| user_token:",
          any(c["name"] == "user_token" for c in cookies))

    captured: list[dict] = []
    channel = detect_channel() or ""

    with sync_playwright() as pw:
        launch = {"headless": False}
        if channel:
            launch["channel"] = channel
        browser = pw.chromium.launch(**launch)
        ctx = browser.new_context(locale="zh-CN", timezone_id="Asia/Shanghai",
                                  viewport={"width": 1400, "height": 900})
        ctx.add_init_script(STEALTH_INIT)
        ctx.add_cookies(cookies)

        def on_request(req):
            if "/chat/completion" in req.url:
                rec = {"url": req.url, "method": req.method,
                       "headers": dict(req.headers)}
                try:
                    rec["post_data"] = req.post_data
                except Exception:
                    rec["post_data"] = None
                captured.append(rec)

        ctx.on("request", on_request)
        page = ctx.new_page()
        page.goto("https://www.doubao.com/chat/", wait_until="domcontentloaded",
                  timeout=60_000)
        time.sleep(5)

        for _ in range(4):
            page.keyboard.press("Escape")
            time.sleep(0.4)

        composer = None
        for sel in ("[contenteditable=true]", "textarea"):
            for el in page.query_selector_all(sel):
                if el.is_visible():
                    composer = el
                    break
            if composer:
                break

        if composer is None:
            print("no composer - session may be invalid; page text:",
                  page.inner_text("body")[:200].replace("\n", " "))
            browser.close()
            return 1

        print("composer found, typing")
        composer.click()
        page.keyboard.type("你好", delay=60)
        time.sleep(0.6)
        page.keyboard.press("Enter")

        t = time.time() + 40
        while time.time() < t and not captured:
            time.sleep(1)

        browser.close()

    if not captured:
        print("no /chat/completion captured")
        return 1

    rec = captured[0]
    print("\nURL:", rec["url"][:400])
    print("\nheaders:")
    for k, v in sorted(rec["headers"].items()):
        print("  %-28s %s" % (k, str(v)[:90]))
    print("\npost_data:")
    print(" ", (rec.get("post_data") or "")[:1600])

    OUT.write_text(json.dumps(captured, ensure_ascii=False, indent=1)[:2_000_000],
                   encoding="utf-8")
    print("\nsaved:", OUT.name)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
