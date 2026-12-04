"""Log in through a real browser window, then harvest the session over CDP.

Why this exists: the client's own login is "phone number + SMS code", and the
SMS step is gated by a slider captcha. A human solves that in one second; a
headless script cannot solve it at all (and shouldn't try — it is the vendor's
anti-automation control).

So we do the honest thing: open a real browser on the login page, let the human
type the number, the code and drag the slider, and read the resulting cookies
over the DevTools protocol. No export files, no copy-paste, and HttpOnly cookies
(``sessionid``) come along because CDP sees the whole jar.

This also sidesteps Chrome/Edge's App-Bound Encryption: we never touch the
cookie database on disk, we ask the running browser.

Usage
-----
    python -m doubao_client login --browser
"""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from .params import BASE_URL
from .session import Session

LOGIN_URL = BASE_URL + "/chat/"
PROFILE_DIR = Path(
    os.environ.get("DOUBAO_BROWSER_PROFILE")
    or (Path(__file__).resolve().parent.parent / ".browser-profile")
)

# Only cookies for these domains are adopted; the CDP jar also holds
# bytedance/monitoring cookies that must not leak into the API session.
COOKIE_DOMAIN_SUFFIX = "doubao.com"

BROWSER_CANDIDATES = [
    r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe",
    r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe",
    r"%ProgramFiles%\Google\Chrome\Application\chrome.exe",
    r"%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe",
    r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe",
]


class BrowserLoginError(RuntimeError):
    pass


def _expand(template: str) -> str:
    return os.path.expandvars(template)


def find_browser(preferred: str | None = None) -> str:
    """Return the path of an installed Chromium-family browser."""
    if preferred:
        if Path(preferred).is_file():
            return preferred
        raise BrowserLoginError("browser not found: %s" % preferred)
    for template in BROWSER_CANDIDATES:
        path = _expand(template)
        if Path(path).is_file():
            return path
    raise BrowserLoginError(
        "no Chrome/Edge found; pass --browser-exe <path> or use --cookie-file")


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


# --------------------------------------------------------------------------- #
# minimal DevTools protocol client
# --------------------------------------------------------------------------- #
class CDP:
    """Tiny synchronous CDP client over one page target."""

    def __init__(self, ws_url: str, timeout: float = 20.0) -> None:
        try:
            import websocket  # websocket-client
        except ImportError as exc:  # pragma: no cover - dependency guard
            raise BrowserLoginError(
                "websocket-client is required: pip install websocket-client") from exc
        self._ws = websocket.create_connection(ws_url, timeout=timeout)
        self._next = 0

    def call(self, method: str, **params: Any) -> dict[str, Any]:
        self._next += 1
        msg_id = self._next
        self._ws.send(json.dumps({"id": msg_id, "method": method, "params": params}))
        deadline = time.time() + 20
        while time.time() < deadline:
            raw = self._ws.recv()
            if not raw:
                continue
            try:
                msg = json.loads(raw)
            except ValueError:
                continue
            if msg.get("id") != msg_id:
                continue          # event, not our reply
            if "error" in msg:
                raise BrowserLoginError("%s failed: %s" % (method, msg["error"]))
            return msg.get("result", {})
        raise BrowserLoginError("timeout waiting for %s" % method)

    def close(self) -> None:
        try:
            self._ws.close()
        except Exception:
            pass


def _http_json(url: str, timeout: float = 3.0) -> Any:
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


# --------------------------------------------------------------------------- #
# the login flow
# --------------------------------------------------------------------------- #
@dataclass
class BrowserLogin:
    session: Session = field(default_factory=Session)
    browser_exe: str | None = None
    url: str = LOGIN_URL
    profile_dir: Path = PROFILE_DIR
    port: int = 0
    _proc: subprocess.Popen[bytes] | None = None
    _cdp: CDP | None = None

    # -- lifecycle ---------------------------------------------------------- #
    def start(self) -> str:
        exe = find_browser(self.browser_exe)
        self.port = self.port or _free_port()
        self.profile_dir.mkdir(parents=True, exist_ok=True)

        args = [
            exe,
            "--remote-debugging-port=%d" % self.port,
            "--remote-allow-origins=*",
            "--user-data-dir=%s" % self.profile_dir,
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-features=Translate",
            self.url,
        ]
        flags = 0
        if os.name == "nt":
            flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        self._proc = subprocess.Popen(args, close_fds=True, creationflags=flags)

        deadline = time.time() + 25
        last_error = ""
        while time.time() < deadline:
            try:
                _http_json("http://127.0.0.1:%d/json/version" % self.port)
                return self._ws_url()
            except Exception as exc:          # not up yet
                last_error = str(exc)
                time.sleep(0.4)
        raise BrowserLoginError("browser debugging port never came up (%s)" % last_error)

    def _ws_url(self) -> str:
        targets = _http_json("http://127.0.0.1:%d/json/list" % self.port)
        pages = [t for t in targets if t.get("type") == "page" and t.get("webSocketDebuggerUrl")]
        if not pages:
            raise BrowserLoginError("no page target in the browser")
        # prefer the doubao tab
        pages.sort(key=lambda t: 0 if "doubao.com" in (t.get("url") or "") else 1)
        return pages[0]["webSocketDebuggerUrl"]

    def connect(self) -> None:
        if self._cdp is None:
            self._cdp = CDP(self._ws_url())
            self._cdp.call("Network.enable")

    def stop(self, close_browser: bool = False) -> None:
        if self._cdp is not None:
            if close_browser:
                try:
                    self._cdp.call("Browser.close")
                except Exception:
                    pass
            self._cdp.close()
            self._cdp = None
        if close_browser and self._proc is not None:
            try:
                self._proc.wait(timeout=8)
            except Exception:
                try:
                    self._proc.terminate()
                except Exception:
                    pass
        self._proc = None

    # -- cookies ------------------------------------------------------------ #
    def cookies(self) -> dict[str, str]:
        self.connect()
        assert self._cdp is not None
        result = self._cdp.call("Network.getAllCookies")
        jar: dict[str, str] = {}
        for cookie in result.get("cookies") or []:
            domain = (cookie.get("domain") or "").lstrip(".").lower()
            name = cookie.get("name")
            value = cookie.get("value")
            if not name or not value:
                continue
            if not domain.endswith(COOKIE_DOMAIN_SUFFIX):
                continue
            jar[name] = value
        return jar

    def has_login(self, jar: dict[str, str] | None = None) -> bool:
        jar = jar if jar is not None else self.cookies()
        return any(jar.get(k) for k in ("sessionid", "sessionid_ss", "sid_tt"))

    # -- the whole thing ---------------------------------------------------- #
    def wait_for_login(self, timeout: float = 300.0, interval: float = 2.0,
                       on_tick: Callable[[dict[str, str]], None] | None = None) -> Session:
        deadline = time.time() + timeout
        announced = set()
        while time.time() < deadline:
            jar = self.cookies()
            for name in ("ttwid", "s_v_web_id", "passport_csrf_token"):
                if jar.get(name) and name not in announced:
                    announced.add(name)
            if on_tick is not None:
                on_tick(jar)
            if any(jar.get(k) for k in ("sessionid", "sessionid_ss", "sid_tt")):
                self.session.cookies.update(jar)
                return self.session
            time.sleep(interval)
        raise BrowserLoginError(
            "timed out after %.0fs without a sessionid cookie" % timeout)


def login_with_browser(session: Session | None = None, *, timeout: float = 300.0,
                       browser_exe: str | None = None, close: bool = False,
                       quiet: bool = False) -> Session:
    """Open a browser, let the human log in, return the filled session."""
    sess = session if session is not None else Session()
    flow = BrowserLogin(session=sess, browser_exe=browser_exe)

    def out(msg: str) -> None:
        if not quiet:
            print(msg, flush=True)

    out("opening %s" % (browser_exe or "browser"))
    flow.start()
    out("browser is up — log in there (phone number + SMS code + slider)")

    try:
        def tick(jar: dict[str, str]) -> None:
            if jar.get("ttwid"):
                out("  … waiting (ttwid seen, still no sessionid)")

        sess = flow.wait_for_login(timeout=timeout, on_tick=tick)
    finally:
        flow.stop(close_browser=close)

    sess.note = "browser login via CDP"
    return sess
