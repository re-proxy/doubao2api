"""Playwright-driven login: a real Chromium does the work.

This is the B half of A+B. The desktop client embeds Chromium, so a real Chromium is
the faithful stand-in: same engine, same fingerprint surface, same WebGL/canvas data.

Two modes:

  headful (default)  opens a visible window on the user's machine. The human solves
                     the slider / types the SMS code. This is the reliable path.
  headless           works in a container, but doubao's risk control may refuse a
                     windowless browser. Kept for completeness, not promised.

The result is a cookie jar handed back to the caller, identical in shape to what the
manual import produces, so nothing downstream needs to know which path was used.

Requires the optional dependency:
    pip install playwright
    python -m playwright install chromium
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Callable

LOGIN_URL = "https://www.doubao.com/chat/"
# cookies that must be present for the session to be usable.
# The web build uses user_token / flow_cur_user_sec_id; sessionid is the desktop
# client's credential. Accepting either is what makes a real browser login count.
REQUIRED = ("user_token", "flow_cur_user_sec_id",
            "sessionid", "sessionid_ss", "sid_tt")

# A real Chromium is already installed on most desktops. Using it avoids a ~680 MB
# Playwright download, and — more importantly — it is the same engine family the
# desktop client embeds, so the fingerprint surface matches.
CHANNEL_CANDIDATES = ("chrome", "msedge")

# The automation flag is the single most obvious tell. Playwright exposes it as
# navigator.webdriver === true; the desktop client (CEF) reports false.
STEALTH_INIT = """
Object.defineProperty(navigator, 'webdriver', { get: () => false });
Object.defineProperty(navigator, 'plugins', { get: () => [1, 2, 3, 4, 5] });
Object.defineProperty(navigator, 'languages', { get: () => ['zh-CN', 'zh', 'en'] });
window.chrome = window.chrome || { runtime: {} };
"""


class BrowserLoginError(RuntimeError):
    def __init__(self, message: str, hint: str = "") -> None:
        super().__init__(message)
        self.hint = hint


@dataclass
class BrowserLoginResult:
    cookies: dict[str, str] = field(default_factory=dict)
    device_id: str = ""
    user_agent: str = ""
    elapsed_s: float = 0.0
    mode: str = ""

    def has_session(self) -> bool:
        return any(k in self.cookies for k in REQUIRED)


def _import_playwright() -> Any:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as e:  # pragma: no cover - depends on optional install
        raise BrowserLoginError(
            "playwright 未安装",
            hint="pip install playwright && python -m playwright install chromium",
        ) from e
    return sync_playwright


def login_with_browser(*, headless: bool = False, timeout_s: float = 300.0,
                       url: str = LOGIN_URL,
                       channel: str = "",
                       on_ready: Callable[[str], None] | None = None,
                       poll_s: float = 2.0) -> BrowserLoginResult:
    """Open a real browser, let the human log in, return the cookies.

    `channel` selects an installed browser ("chrome", "msedge", or "" for whatever
    Playwright has bundled). Using an installed browser is preferred: no 680 MB
    download, and it is the same engine family as the client.

    `on_ready(url)` is called once the page is loaded so a caller can show the user
    what to do. The function then polls for a `sessionid` cookie until `timeout_s`.
    """
    sync_playwright = _import_playwright()
    started = time.time()

    with sync_playwright() as pw:
        launch_args: dict[str, Any] = {"headless": headless}
        used = channel or "bundled"
        if channel:
            launch_args["channel"] = channel
        try:
            browser = pw.chromium.launch(**launch_args)
        except Exception as e:  # pragma: no cover - environment dependent
            if channel:
                # fall back to the bundled build, then explain
                try:
                    browser = pw.chromium.launch(headless=headless)
                    used = "bundled"
                except Exception as e2:
                    raise BrowserLoginError(
                        "无法启动浏览器（channel=%s 与本机都不行）" % channel,
                        hint="确认已安装 Chrome/Edge，或运行 "
                             "python -m playwright install chromium "
                             "(错误: %s)" % str(e2)[:100],
                    ) from e2
            else:
                raise BrowserLoginError(
                    "无法启动 Chromium",
                    hint="先运行: python -m playwright install chromium "
                         "(错误: %s)" % str(e)[:120],
                ) from e

        context = browser.new_context(
            viewport={"width": 1280, "height": 860},
            locale="zh-CN",
            timezone_id="Asia/Shanghai",
        )
        # hide the automation flag: the desktop client reports webdriver=false
        try:
            context.add_init_script(STEALTH_INIT)
        except Exception:
            pass

        page = context.new_page()
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=60_000)
        except Exception:
            pass  # slow networks; keep going and poll for cookies

        if on_ready:
            try:
                on_ready(url)
            except Exception:
                pass

        result = BrowserLoginResult(mode=used)
        deadline = started + timeout_s
        last_report = 0.0
        while time.time() < deadline:
            try:
                jar = {c["name"]: c["value"] for c in context.cookies()
                       if "doubao.com" in (c.get("domain") or "")}
            except Exception:
                jar = {}

            # progress: show what the browser is doing, so a failed attempt is
            # diagnosable instead of a bare timeout
            now = time.time()
            if now - last_report >= 15:
                last_report = now
                try:
                    where = page.url[:70]
                except Exception:
                    where = "(page closed)"
                try:
                    logged_in = page.evaluate(
                        "() => !!(window.location.href.indexOf('/chat') >= 0)"
                        " && !document.querySelector('[class*=login]')")
                except Exception:
                    logged_in = None
                print("    [%3.0fs] url=%s cookies=%d login_ui=%s"
                      % (now - started, where, len(jar),
                         "-" if logged_in is None else ("gone" if logged_in else "present")),
                      flush=True)

            if any(k in jar for k in REQUIRED):
                result.cookies = jar
                result.device_id = jar.get("passport_web_did", "")
                try:
                    result.user_agent = page.evaluate("navigator.userAgent")
                except Exception:
                    result.user_agent = ""
                break
            if page.is_closed():
                raise BrowserLoginError("浏览器窗口被关闭了，登录未完成",
                                        hint="重新运行即可")
            time.sleep(poll_s)

        result.elapsed_s = round(time.time() - started, 1)
        if not result.has_session():
            result.mode = used + " (timeout)"
        try:
            context.close()
        except Exception:
            pass
        try:
            browser.close()
        except Exception:
            pass

    if not result.has_session():
        raise BrowserLoginError(
            "等待超时，没有拿到 sessionid（%.0f 秒）" % timeout_s,
            hint="确认已在打开的窗口里完成手机号+验证码登录；"
                 "若页面提示风控，请改用有头模式（headless=False）",
        )
    return result


def detect_channel() -> str:
    """Return an installed Chromium channel, or "" if none is found."""
    import os
    import sys

    if not sys.platform.startswith("win"):
        return ""

    candidates = []
    for env in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
        root = os.environ.get(env)
        if root:
            candidates.append(os.path.join(
                root, "Google", "Chrome", "Application", "chrome.exe"))
            candidates.append(os.path.join(
                root, "Microsoft", "Edge", "Application", "msedge.exe"))
    for path in candidates:
        if os.path.exists(path):
            return "chrome" if "Chrome" in path else "msedge"
    return ""


def cookies_to_header(cookies: dict[str, str]) -> str:
    return "; ".join("%s=%s" % (k, v) for k, v in cookies.items())


def parse_cookie_header(raw: str) -> dict[str, str]:
    """Parse what the user pastes: a Cookie header, or a document.cookie string."""
    text = (raw or "").strip()
    if not text:
        return {}
    # a full "Cookie: a=1; b=2" line
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.lower().startswith("cookie:"):
            text = stripped.split(":", 1)[1]
            break
    else:
        # take the last non-empty line that looks like pairs
        candidates = [l.strip() for l in text.splitlines() if "=" in l]
        if candidates:
            text = candidates[-1]

    jar: dict[str, str] = {}
    for part in text.split(";"):
        part = part.strip()
        if not part or "=" not in part:
            continue
        key, value = part.split("=", 1)
        key = key.strip()
        if key:
            jar[key] = value.strip()
    return jar
