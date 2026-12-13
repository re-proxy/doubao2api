"""Watch every request a real browser makes on doubao.com, and log whether it carried
a Cookie header.

Claim to test: most requests to Doubao carry NO cookies at all.

Why it matters: if true, then
  * the "you must export cookies" framing is wrong for most of the protocol
  * a sessionid is only needed by the handful of endpoints that actually use it
  * our importer's job is much narrower than assumed

Run it, log in in the window, click around, and read the table. The tool records
for each request: method, host, path, cookie names present, and status.

    python tools/watch_requests.py
"""

from __future__ import annotations

import json
import sys
import time
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "reference" / "request_cookie_audit.json"
URL = "https://www.doubao.com/chat/"

# hosts that are obviously not the API
STATIC_HOSTS = ("lf-", "lf1-", "lf2-", "lf3-", "lf6-", "mon.", "vcs.", "mcs.",
                "p3-", "p26-", "p9-", "vod", "bytetos", "bytegoofy", "zijieapi")


def main() -> int:
    from playwright.sync_api import sync_playwright

    from doubao_client.browser_login import STEALTH_INIT, detect_channel

    channel = detect_channel()
    records: list[dict] = []
    t0 = time.time()

    with sync_playwright() as pw:
        launch = {"headless": False}
        if channel:
            launch["channel"] = channel
        browser = pw.chromium.launch(**launch)
        ctx = browser.new_context(locale="zh-CN", timezone_id="Asia/Shanghai",
                                  viewport={"width": 1280, "height": 860})
        ctx.add_init_script(STEALTH_INIT)

        def on_request(req):
            try:
                headers = req.all_headers()
            except Exception:
                headers = {}
            cookie = headers.get("cookie", "") or ""
            names = [p.split("=", 1)[0].strip() for p in cookie.split(";") if "=" in p]
            records.append({
                "t": round(time.time() - t0, 1),
                "method": req.method,
                "url": req.url,
                "host": req.url.split("/")[2] if "//" in req.url else "",
                "path": "/" + req.url.split("/", 3)[3].split("?")[0]
                        if req.url.count("/") >= 3 else "",
                "cookie_names": names,
                "cookie_len": len(cookie),
                "resource_type": req.resource_type,
                "had_cookie_header": "cookie" in {k.lower() for k in headers},
            })

        ctx.on("request", on_request)

        page = ctx.new_page()
        page.goto(URL, wait_until="domcontentloaded", timeout=60_000)
        print("=" * 68)
        print("窗口已打开。请做三件事，让样本覆盖真实用法：")
        print("  1. 登录（手机号 + 验证码）")
        print("  2. 随便聊两句")
        print("  3. 等 20 秒不要关闭窗口")
        print("=" * 68)

        deadline = time.time() + 300
        while time.time() < deadline:
            if page.is_closed():
                break
            time.sleep(1)

        cookies = [c for c in ctx.cookies() if "doubao.com" in (c.get("domain") or "")]
        browser.close()

    print("\n共记录 %d 个请求，浏览器最终持有 %d 个 cookie\n"
          % (len(records), len(cookies)))

    # split by whether a Cookie header was present
    with_cookie = [r for r in records if r["had_cookie_header"]]
    without = [r for r in records if not r["had_cookie_header"]]

    print("带 Cookie 头的请求 : %d (%.0f%%)"
          % (len(with_cookie), 100.0 * len(with_cookie) / max(1, len(records))))
    print("不带 Cookie 的请求 : %d (%.0f%%)"
          % (len(without), 100.0 * len(without) / max(1, len(records))))

    print("\n--- 按资源类型 ---")
    by_type = Counter((r["resource_type"], r["had_cookie_header"]) for r in records)
    for (rtype, had), n in sorted(by_type.items(), key=lambda kv: -kv[1]):
        print("  %-14s cookie=%-5s %d" % (rtype, had, n))

    print("\n--- 带 Cookie 的 API 请求（xhr/fetch，非静态资源）---")
    api = [r for r in with_cookie
           if r["resource_type"] in ("xhr", "fetch", "document")]
    for r in api[:25]:
        print("  [%5.1fs] %-5s %-42s %d cookies"
              % (r["t"], r["method"], r["path"][:42] or r["host"], len(r["cookie_names"])))
    if len(api) > 25:
        print("  … 另有 %d 个" % (len(api) - 25))

    print("\n--- 不带 Cookie 的 API 请求 ---")
    api_no = [r for r in without
              if r["resource_type"] in ("xhr", "fetch")]
    for r in api_no[:20]:
        print("  [%5.1fs] %-5s %-42s" % (r["t"], r["method"],
                                          r["path"][:42] or r["host"]))
    if len(api_no) > 20:
        print("  … 另有 %d 个" % (len(api_no) - 20))

    # which cookie names actually appear, and how often
    print("\n--- 请求中出现最多的 cookie 名 ---")
    names = Counter()
    for r in with_cookie:
        names.update(r["cookie_names"])
    for name, n in names.most_common(15):
        print("  %-24s %d" % (name, n))

    OUT.write_text(json.dumps({
        "total": len(records),
        "with_cookie": len(with_cookie),
        "without_cookie": len(without),
        "records": records,
        "browser_cookies": [{"name": c["name"], "httpOnly": c.get("httpOnly")}
                            for c in cookies],
    }, ensure_ascii=False, indent=1), encoding="utf-8")
    print("\n明细写入 %s" % OUT.name)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
