"""Compare our /chat/completion request with what the browser actually sends.

Login now works: user_token (136 chars), passport_csrf_token, s_v_web_id are all
captured. Yet generation still answers 710022002. So the difference is in the
REQUEST, not the credentials.

Capture the browser's own /chat/completion call - method, URL, query, headers,
body - and diff it against ours. Whatever the browser sends that we do not is the
answer.

    python tools/diff_chat_request.py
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
                                  viewport={"width": 1280, "height": 860})
        ctx.add_init_script(STEALTH_INIT)

        def on_request(req):
            if "/chat/completion" not in req.url:
                return
            info = {"method": req.method, "url": req.url,
                    "resource_type": req.resource_type}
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

        print("[1] 请在窗口里：登录（如果还没登录），然后发一条消息")
        print("    需要捕获一次真实的 /chat/completion 请求，最多 300 秒")

        deadline = time.time() + 300
        while time.time() < deadline and not captured:
            if page.is_closed():
                break
            time.sleep(1)

        cookies = [c for c in ctx.cookies() if "doubao.com" in (c.get("domain") or "")]
        browser.close()

    if not captured:
        print("[2] 没有捕获到 /chat/completion（消息没发出去？）")
        return 1

    req = captured[0]
    print("[2] 捕获到 %d 次调用，取第一次" % len(captured))
    print("     method:", req["method"])
    print("     url   :", req["url"][:120])

    query = req["url"].split("?", 1)[1] if "?" in req["url"] else ""
    print("\n[3] 浏览器发送的 query 参数：")
    for part in query.split("&"):
        if part:
            print("      ", part[:100])

    print("\n[4] 浏览器发送的请求头（去掉 cookie）：")
    for k, v in sorted(req["headers"].items()):
        if k.lower() == "cookie":
            continue
        print("      %-28s %s" % (k, str(v)[:70]))

    print("\n[5] cookie 头里有哪些名字：")
    cookie = req["headers"].get("cookie", "")
    names = [p.split("=", 1)[0].strip() for p in cookie.split(";") if "=" in p]
    print("      ", ", ".join(names) or "(none)")

    data = req.get("post_data")
    print("\n[6] 请求体（前 500 字）：")
    print("      ", (data or "(none)")[:500])

    OUT.write_text(json.dumps({
        "request": {k: v for k, v in req.items() if k != "headers"},
        "headers": {k: v for k, v in req["headers"].items() if k.lower() != "cookie"},
        "cookie_names": names,
        "browser_cookies": [{"name": c["name"], "httpOnly": c.get("httpOnly")}
                            for c in cookies],
    }, ensure_ascii=False, indent=1), encoding="utf-8")
    print("\n[7] 明细写入 %s" % OUT.name)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
