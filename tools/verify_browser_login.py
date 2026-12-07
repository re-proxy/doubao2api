"""Verify the Playwright channel can actually start Chromium and read cookies.

Does NOT complete a login (that needs a human). It checks:
  * playwright imports and Chromium launches
  * the doubao.com page loads
  * cookies for the domain can be read back through the same code path the
    login uses

    python tools/verify_browser_login.py
    python tools/verify_browser_login.py --headless
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

from doubao_client.browser_login import (LOGIN_URL, BrowserLoginError,
                                         cookies_to_header, parse_cookie_header)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--headless", action="store_true")
    ap.add_argument("--url", default=LOGIN_URL)
    ap.add_argument("--channel", default="",
                    help="chrome / msedge; empty means auto-detect, 'bundled' forces "
                         "the Playwright download")
    args = ap.parse_args()

    channel = args.channel
    if not channel:
        from doubao_client.browser_login import detect_channel

        channel = detect_channel()
    if channel == "bundled":
        channel = ""
    print("channel: %s" % (channel or "playwright bundled"))

    try:
        from playwright.sync_api import sync_playwright
    except ImportError as e:
        print("playwright 未安装:", e)
        print("  pip install playwright && python -m playwright install chromium")
        return 1

    print("launching chromium (headless=%s)…" % args.headless)
    try:
        with sync_playwright() as pw:
            launch_kwargs = {"headless": args.headless}
            if channel:
                launch_kwargs["channel"] = channel
            browser = pw.chromium.launch(**launch_kwargs)
            ctx = browser.new_context(locale="zh-CN",
                                      viewport={"width": 1280, "height": 860})
            from doubao_client.browser_login import STEALTH_INIT

            ctx.add_init_script(STEALTH_INIT)
            page = ctx.new_page()
            resp = page.goto(args.url, wait_until="domcontentloaded", timeout=60_000)
            print("  status    :", resp.status if resp else "?")
            print("  title     :", page.title()[:60])
            print("  url       :", page.url[:80])

            jar = {c["name"]: c["value"] for c in ctx.cookies()
                   if "doubao.com" in (c.get("domain") or "")}
            print("  cookies   :", len(jar))
            for name in ("ttwid", "sessionid", "passport_web_did"):
                present = "yes" if jar.get(name) else "no"
                print("    %-20s %s" % (name, present))

            ua = page.evaluate("navigator.userAgent")
            print("  ua        :", ua[:70])

            # the cookie header round-trip used by the collect endpoint
            header = cookies_to_header(jar)
            back = parse_cookie_header(header)
            print("  roundtrip :", "ok" if back == jar else "MISMATCH")

            # is the fingerprint surface real in this build?
            fp = page.evaluate(
                "() => ({cores: navigator.hardwareConcurrency,"
                " webdriver: navigator.webdriver,"
                " canvas: !!(document.createElement('canvas').getContext('2d')),"
                " webgl: (() => { try { const c = document.createElement('canvas');"
                "   return !!c.getContext('webgl'); } catch (e) { return false; } })()})")
            print("  fingerprint:", fp)

            browser.close()
    except BrowserLoginError as e:
        print("failed:", e, "|", e.hint)
        return 1
    except Exception as e:
        print("failed:", str(e)[:200])
        return 1

    print("\nOK — the browser channel works.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
