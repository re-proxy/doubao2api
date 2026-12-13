"""Record EVERY request while a message is sent, then show what the client used.

Previous attempts filtered on "/chat/completion" and captured nothing, which means
either the send did not happen or the endpoint is named differently in the current
web build. Stop guessing: log everything and look.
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
OUT = ROOT / "reference" / "all_requests.json"
URL = "https://www.doubao.com/chat/"


def main() -> int:
    from playwright.sync_api import sync_playwright

    from doubao_client.browser_login import STEALTH_INIT, detect_channel

    channel = detect_channel()
    records: list[dict] = []
    marker = {"sent_at": 0.0}

    with sync_playwright() as pw:
        launch = {"headless": False}
        if channel:
            launch["channel"] = channel
        browser = pw.chromium.launch(**launch)
        ctx = browser.new_context(locale="zh-CN", timezone_id="Asia/Shanghai",
                                  viewport={"width": 1400, "height": 900})
        ctx.add_init_script(STEALTH_INIT)

        def on_request(req):
            if req.method not in ("POST", "PUT"):
                return
            info = {"t": round(time.time() - marker["sent_at"], 1) if marker["sent_at"] else -1,
                    "method": req.method, "url": req.url,
                    "type": req.resource_type}
            try:
                info["post_data"] = (req.post_data or "")[:400]
            except Exception:
                info["post_data"] = None
            records.append(info)

        ctx.on("request", on_request)
        page = ctx.new_page()
        page.goto(URL, wait_until="domcontentloaded", timeout=60_000)

        cookies = {c["name"]: c["value"] for c in ctx.cookies()
                   if "doubao.com" in (c.get("domain") or "")}
        if "user_token" not in cookies:
            print("[1] 请在窗口里登录（最多 240 秒）")
            deadline = time.time() + 240
            while time.time() < deadline:
                cookies = {c["name"]: c["value"] for c in ctx.cookies()
                           if "doubao.com" in (c.get("domain") or "")}
                if "user_token" in cookies:
                    break
                time.sleep(2)
            if "user_token" not in cookies:
                print("    未登录")
                browser.close()
                return 1
            page.goto(URL, wait_until="domcontentloaded", timeout=60_000)

        print("[2] 已登录。自动发送一条消息")
        composer = None
        deadline = time.time() + 40
        while time.time() < deadline and composer is None:
            for sel in ("textarea", "[contenteditable=true]", "[role=textbox]",
                        ".semi-input-textarea", "[data-testid=chat_input_input]"):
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
            print("    找不到输入框，候选元素：")
            info = page.evaluate("""() => {
                const out = [];
                document.querySelectorAll('textarea,[contenteditable],input,[role=textbox]')
                  .forEach(e => out.push({tag: e.tagName,
                    cls: (e.className||'').toString().slice(0,50),
                    ce: e.isContentEditable, vis: !!(e.offsetWidth||e.offsetHeight)}));
                return out.slice(0, 15);
            }""")
            print(json.dumps(info, ensure_ascii=False, indent=1))
            browser.close()
            return 1

        records.clear()
        marker["sent_at"] = time.time()
        composer.click()
        page.keyboard.type("你好", delay=50)
        time.sleep(0.5)
        page.keyboard.press("Enter")
        print("    已按回车，等待 20 秒收集请求")

        time.sleep(20)
        browser.close()

    print("\n[3] 发送后共 %d 个 POST/PUT 请求：" % len(records))
    for r in records:
        print("  [%5.1fs] %-5s %-52s" % (r["t"], r["method"], r["url"][:52]))

    # look for the generation call by content, not by a guessed path
    hits = [r for r in records
            if any(k in (r.get("post_data") or "")
                   for k in ("content_block", "messages", "text_block", "uplink"))]
    print("\n[4] 看起来像生成请求的（body 含 messages/content_block）：")
    for r in hits[:5]:
        print("  ", r["url"][:110])
        print("     body:", (r.get("post_data") or "")[:200])

    OUT.write_text(json.dumps(records, ensure_ascii=False, indent=1), encoding="utf-8")
    print("\n[5] 全部写入 %s" % OUT.name)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
