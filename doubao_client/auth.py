"""Headless QR-code login for doubao.com — no browser, no Playwright.

The desktop client renders the login QR itself: it signs in through the same
passport web API the website uses, then reloads the page once the phone
confirms.  We reproduce exactly that handshake with plain HTTP requests.

Flow (all endpoints and parameters were read out of the 2.37.18 web bundle;
see the provenance comments on each constant):

  1. GET  /chat/                        -> seeds `ttwid` (and slardar ids)
  2. GET  /passport/safe/csrf_token/     -> `passport_csrf_token` (+ cookie)
  3. GET  /passport/web/get_qrcode/      -> {token, qrcode (base64 PNG), ...}
  4. GET  /passport/web/check_qrconnect/ -> status: new/scanned/confirmed/...
  5. GET  /passport/account/info/v2/     -> confirms the cookie jar is logged in

Everything here is stdlib + `requests`; nothing runs at import time.

Cookie boundary
---------------
The public API of this module is :class:`Session` (from ``.session``), whose
``cookies`` is a plain ``dict``.  Internally we keep a ``requests.Session`` so
``Set-Cookie`` bookkeeping (domains, expiry) is handled for us, and we mirror
the jar back into the dict after every request.  Only names are ever logged —
values must be truncated to 6 characters when printed (see ``docs/LOGIN.md``).
"""

from __future__ import annotations

import base64
import json
import os
import re
import secrets
import time
from pathlib import Path
from typing import Any, Callable

import requests
from requests.cookies import create_cookie

from .params import AID, BASE_URL, PC_VERSION, VERSION_CODE, USER_AGENT, common_params
from .session import KEY_COOKIES, Session

# The passport endpoints are *web* endpoints. Presenting the desktop client's
# Electron UA to them is a fingerprint mismatch: the server answers
# 2046 (为保证账号安全，暂不支持此操作) right after the phone confirms.
# DOUBAO_LOGIN_UA=chrome (or "browser") uses a plain Chrome identity instead.
BROWSER_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/147.0.0.0 Safari/537.36"
)
_UA_CHOICE = (os.environ.get("DOUBAO_LOGIN_UA") or "").strip().lower()
LOGIN_UA_BROWSER = _UA_CHOICE in ("chrome", "browser", "web")
LOGIN_UA = BROWSER_UA if LOGIN_UA_BROWSER else USER_AGENT

__all__ = [
    "AuthError",
    "QRLogin",
    "login_with_qr",
    "import_cookies",
    "png_size",
    "KEY_COOKIES",
]

# --------------------------------------------------------------------------- #
# endpoints
# --------------------------------------------------------------------------- #
# Provenance: `recon/bizpak/e00092_94.js` @197880-198050 (the endpoint table,
# `let n="/passport/web"` at @197542):
#     GET_QRCODE:      `${n}/get_qrcode/`
#     CHECK_QRCONNECT: `${n}/check_qrconnect/`
#     SCAN_QRCODE:     `${n}/scan_qrcode/`        (phone side, not used here)
#     CONFIRM_QRCODE:  `${n}/confirm_qrcode/`     (phone side, not used here)
PASSPORT_WEB = "/passport/web"
GET_QRCODE_PATH = PASSPORT_WEB + "/get_qrcode/"
CHECK_QRCONNECT_PATH = PASSPORT_WEB + "/check_qrconnect/"
# Provenance: `e00091_93.js` @7114700 - the csrf bootstrap
#   `let t = `${host}/passport/safe/csrf_token/`` ... `e.data.passport_csrf_token`
CSRF_TOKEN_PATH = "/passport/safe/csrf_token/"
# Provenance: `e00092_94.js` @197880 endpoint table, CHECK_LOGIN:
#   `"/passport/account/info/v2/"` (used by the client to test the session)
ACCOUNT_INFO_PATH = "/passport/account/info/v2/"
CHAT_PATH = "/chat/"

GET_QRCODE_URL = BASE_URL + GET_QRCODE_PATH
CHECK_QRCONNECT_URL = BASE_URL + CHECK_QRCONNECT_PATH
CSRF_TOKEN_URL = BASE_URL + CSRF_TOKEN_PATH
ACCOUNT_INFO_URL = BASE_URL + ACCOUNT_INFO_PATH
CHAT_URL = BASE_URL + CHAT_PATH

# Provenance: `e00128_130.js` @4980: `let U=()=>"https://www.doubao.com"` and
# `getQrcode({next:U(), ...})` / `checkQrconnect({next:U(), token:e})`.
# The MFA variant sends the same value in *both* `next` and `service`
# (`e00128_130.js` @34677), and the SSO variant of the SDK only sends
# `service` — so we send both, which the live endpoint accepts (verified).
NEXT_URL = BASE_URL

# Provenance: `e00091_93.js` @7129120 request interceptor:
#   `e.headers["x-tt-passport-csrf-token"] = _l()`  (value = csrf token above)
CSRF_HEADER = "x-tt-passport-csrf-token"
CSRF_COOKIE_NAMES = ("passport_csrf_token", "passport_csrf_token_default")

# Upstream `check_qrconnect` status -> our documented status.
# Provenance: `e00095_97.js` @78000-78600 (the QR login component):
#   "confirmed" | "refused" | "scanned" | "expired" | "new"
STATUS_MAP = {
    "new": "pending",
    "scanned": "scanned",
    "confirmed": "confirmed",
    "expired": "expired",
    "refused": "failed",
    "canceled": "failed",
    "cancelled": "failed",
}

# Cookie names the doubao.com API needs — re-exported from `session` so the two
# modules cannot drift; what each one is for is documented in docs/LOGIN.md.
LOGIN_COOKIES = ("sessionid", "sessionid_ss", "sid_tt")

# Per-request timeout.  The contract is "poll() must never hang": every HTTP
# call is bounded, and the blocking helper has its own wall-clock deadline.
REQUEST_TIMEOUT = 10.0
BOOTSTRAP_TIMEOUT = 15.0

# One QR is short-lived: the live service returned `expire_time = now + 59`.
# The client auto-refreshes, at most 5 times per attempt
# (`e00095_97.js` @78450: `_.current < 5`), which we mimic.
MAX_QR_REFRESH = 5
DEFAULT_EXPIRES_IN = 60

PNG_MAGIC = b"\x89PNG\r\n\x1a\n"


class AuthError(RuntimeError):
    """Any login/import failure that the caller must handle."""


# --------------------------------------------------------------------------- #
# small helpers
# --------------------------------------------------------------------------- #
def png_size(data: bytes) -> tuple[int, int]:
    """Return (width, height) from a PNG IHDR chunk, without Pillow.

    Raises AuthError if the payload is not a PNG.
    """
    if not data or len(data) < 24 or not data.startswith(PNG_MAGIC):
        raise AuthError("not a PNG payload (magic bytes missing)")
    if data[12:16] != b"IHDR":
        raise AuthError("PNG without IHDR chunk")
    width = int.from_bytes(data[16:20], "big")
    height = int.from_bytes(data[20:24], "big")
    return width, height


def _decode_data_url(raw: str) -> bytes:
    """Decode `data:image/png;base64,...` into bytes (also accepts bare base64)."""
    if not raw:
        return b""
    if raw.startswith("data:"):
        head, _, payload = raw.partition(",")
        if "base64" not in head:
            return b""
        raw = payload
    raw = raw.strip()
    if not raw:
        return b""
    try:
        blob = base64.b64decode(raw, validate=False)
    except (ValueError, base64.binascii.Error):
        return b""
    return blob if blob.startswith(PNG_MAGIC) else b""


def _truncate(value: str, keep: int = 6) -> str:
    """Cookie values must never be printed in full — keep 6 chars."""
    value = str(value or "")
    return value if len(value) <= keep else value[:keep] + ".."


def _looks_like_json(text: str) -> bool:
    stripped = text.lstrip()
    return stripped.startswith("[") or stripped.startswith("{")


def _cookies_from_json_text(target: dict[str, str], text: str) -> bool:
    """Handle the JSON exports that browser extensions produce.

    Shapes seen in the wild:

      EditThisCookie / Cookie-Editor
        [{"name":"sessionid","value":"...","domain":".doubao.com",
          "path":"/","secure":true,"httpOnly":true,"sameSite":"no_restriction",
          "expirationDate":1796...}]

      "Get cookies.txt LOCALLY" (JSON mode) / Puppeteer storageState
        {"cookies":[{"name":"...","value":"...","domain":"..."}]}

      Chrome DevTools "Copy all as JSON" (Application > Cookies table)
        [{"name":"...","value":"...","domain":"...","path":"/", ...}]

      A plain map          {"sessionid":"...","ttwid":"..."}

    All of them reduce to name/value pairs, which `_cookies_from_mapping` already
    understands; this only has to get the text parsed and reject rubbish.
    """
    try:
        obj = json.loads(text)
    except Exception:
        return False
    if not isinstance(obj, (dict, list)):
        return False
    before = len(target)
    _cookies_from_mapping(target, obj)
    return len(target) > before


def _cookies_from_tabbed(target: dict[str, str], text: str) -> int:
    """Tab-separated `name<TAB>value` pairs, as some extensions emit.

    Distinguished from Netscape by field count: Netscape is 7+ columns and starts
    with a domain (often `.doubao.com`), while this form is exactly two columns.
    """
    count = 0
    for line in text.splitlines():
        line = line.rstrip("\n")
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        fields = [f.strip() for f in line.split("\t")]
        if len(fields) != 2:
            continue
        name, value = fields
        if name and value:
            target[name] = value
            count += 1
    return count


def _merge_cookie_string(target: dict[str, str], raw: str) -> None:
    text = raw.strip()
    if text.lower().startswith("cookie:"):
        text = text[7:]
    for part in text.replace("\r", "\n").replace("\n", ";").split(";"):
        part = part.strip()
        if not part or "=" not in part:
            continue
        name, _, value = part.partition("=")
        name = name.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] == '"':
            value = value[1:-1]
        if name:
            target[name] = value


def _cookies_from_mapping(target: dict[str, str], obj: Any) -> None:
    """Accept {k: v}, {"cookies": ...}, [{"name","value"}], [["n","v"]] ..."""
    if isinstance(obj, dict):
        inner = obj.get("cookies")
        if inner is not None and isinstance(inner, (dict, list)):
            _cookies_from_mapping(target, inner)
            return
        for key, value in obj.items():
            if isinstance(value, (str, int, float, bool)) and value is not None:
                target[str(key)] = str(value)
        return
    if isinstance(obj, list):
        for item in obj:
            if isinstance(item, dict):
                name = item.get("name") or item.get("Name") or item.get("key")
                value = item.get("value", item.get("Value"))
                if name is not None and value is not None:
                    target[str(name)] = str(value)
            elif isinstance(item, (list, tuple)) and len(item) >= 2:
                target[str(item[0])] = str(item[1])


def _cookies_from_netscape(target: dict[str, str], text: str) -> int:
    """Parse a cookies.txt (Netscape) file.  Returns the number of cookies read."""
    count = 0
    for line in text.splitlines():
        line = line.rstrip("\n")
        if not line.strip():
            continue
        if line.startswith("#HttpOnly_"):
            line = line[len("#HttpOnly_"):]
        elif line.lstrip().startswith("#"):
            continue
        fields = line.split("\t")
        if len(fields) < 7:  # tolerate space separated exports
            fields = line.split(None, 6)
        if len(fields) < 7:
            continue
        _domain, _flag, _path, _secure, _expiry, name, value = fields[:7]
        if name.strip():
            target[name.strip()] = value.strip()
            count += 1
    return count


def _looks_like_netscape(text: str) -> bool:
    for line in text.splitlines():
        if not line.strip():
            continue
        if line.startswith("#") and not line.startswith("#HttpOnly_"):
            continue
        return len(line.split("\t")) >= 7
    return False


# --------------------------------------------------------------------------- #
# QR login
# --------------------------------------------------------------------------- #
class QRLogin:
    """Headless passport QR login bound to one :class:`Session`."""

    def __init__(self, session: Session | None = None):
        self.session = session if session is not None else Session()
        self.http = requests.Session()
        self.http.trust_env = True
        self._seeded = False
        self._csrf = ""
        self.expires_at: float = 0.0
        self._load_cookies()

    # -- cookie bridging ---------------------------------------------------- #
    def _load_cookies(self) -> None:
        # Every web login carries a `s_v_web_id` device cookie. Without one the
        # passport server sees a brand-new anonymous device — the exact state in
        # which check_qrconnect answers 2046 (为保证账号安全，暂不支持此操作)
        # once the phone confirms. Generate a stable one and persist it with the
        # session so the same device is presented on the next attempt.
        if not self.session.cookies.get("s_v_web_id"):
            self.session.cookies["s_v_web_id"] = "verify_%s" % secrets.token_hex(16)
            try:  # persist so retries present the *same* device, not a new one
                self.session.save()
            except Exception:
                pass
        for name, value in list(self.session.cookies.items()):
            if not name or value is None:
                continue
            try:
                self.http.cookies.set_cookie(
                    create_cookie(name=str(name), value=str(value),
                                  domain=".doubao.com", path="/")
                )
            except Exception:  # pragma: no cover - malformed names
                continue

    def _sync_back(self) -> None:
        """Mirror the requests jar (doubao.com only) into session.cookies."""
        for cookie in list(self.http.cookies):
            domain = (cookie.domain or "").lstrip(".")
            if domain and not domain.endswith("doubao.com"):
                continue
            if cookie.value is None:
                continue
            self.session.cookies[cookie.name] = cookie.value

    def _csrf_token(self) -> str:
        if self._csrf:
            return self._csrf
        for name in CSRF_COOKIE_NAMES:
            value = self.session.cookies.get(name)
            if value:
                self._csrf = value
                break
        return self._csrf

    # -- request plumbing --------------------------------------------------- #
    def _headers(self, *, html: bool = False) -> dict[str, str]:
        headers = {
            # Default: the desktop client identity (params.py USER_AGENT =
            # "… Doubao/2.37.18 Chrome/147.0.7727.149 Electron/…", from
            # app/manifest.json).
            #
            # DOUBAO_LOGIN_UA=chrome switches to a plain browser identity, because
            # the *passport* endpoints are web endpoints: an Electron-flavoured UA
            # asking for a web login looks inconsistent, and the server answers
            # 2046 ("为保证账号安全，暂不支持此操作") right after the phone
            # confirms. Same account, same cookies — only the UA differs.
            "User-Agent": LOGIN_UA,
            "Accept-Language": "zh-CN,zh;q=0.9",
            # params.py common_headers() sends Referer …/chat/ on every API
            # call; the QR modal lives on that page.
            "Referer": CHAT_URL,
            "Origin": BASE_URL,
        }
        if LOGIN_UA_BROWSER:
            headers.update({
                "sec-ch-ua": '"Chromium";v="147", "Not?A_Brand";v="24", "Google Chrome";v="147"',
                "sec-ch-ua-mobile": "?0",
                "sec-ch-ua-platform": '"Windows"',
                "Sec-Fetch-Dest": "empty",
                "Sec-Fetch-Mode": "cors",
                "Sec-Fetch-Site": "same-origin",
            })
        if html:
            headers["Accept"] = ("text/html,application/xhtml+xml,application/xml;q=0.9,"
                                 "image/avif,image/webp,*/*;q=0.8")
        else:
            headers["Accept"] = "application/json, text/plain, */*"
            csrf = self._csrf_token()
            if csrf:
                headers[CSRF_HEADER] = csrf
        return headers

    def _base_params(self) -> dict[str, str]:
        # params.common_params() carries aid/device_platform/version_code
        # /pc_version/language/region/device_id/tea_uuid ... (see params.py for
        # per-value provenance from the unpacked client).
        params = {k: str(v) for k, v in common_params(self.session).items()}
        # `real_aid` must NOT be sent to the passport endpoints: with it the
        # server answers error_code=22 (非法应用) for both get_qrcode and
        # check_qrconnect (verified live).  The client strips it for its own
        # csrf call too (`overrideParams: {real_aid: void 0}`,
        # e00091_93.js @7115134), so this is not a workaround, it matches the
        # shipped client.
        params.pop("real_aid", None)
        # aid=497858 (app/manifest.json), pc_version=2.37.18 (manifest) and
        # version_code=20800 (biz.pak e07207, `common_params`) — all via
        # params.py, which documents the offsets.
        params["aid"] = AID
        params["pc_version"] = PC_VERSION
        params["version_code"] = VERSION_CODE
        params["device_platform"] = "web"  # e00128_130.js @4980 `device_platform ?? "web"`
        return params

    def _get(self, url: str, params: dict[str, str], *, html: bool = False,
             timeout: float = REQUEST_TIMEOUT) -> requests.Response:
        resp = self.http.get(url, params=params, headers=self._headers(html=html),
                             timeout=timeout)
        self._sync_back()
        return resp

    @staticmethod
    def _json(resp: requests.Response) -> dict[str, Any]:
        try:
            payload = resp.json()
        except ValueError as exc:
            snippet = (resp.text or "")[:160].replace("\n", " ")
            raise AuthError("upstream returned non-JSON (%s): %s"
                            % (resp.status_code, snippet)) from exc
        if not isinstance(payload, dict):
            raise AuthError("upstream returned unexpected JSON: %r" % (payload,))
        return payload

    # -- bootstrap ---------------------------------------------------------- #
    def _refresh_csrf(self) -> str:
        """GET /passport/safe/csrf_token/ and cache the token.

        The client calls this on boot and again before logout / account switch
        (`e00091_93.js` @7115100 `_r=["/passport/web/logout/", ...]`).
        """
        params = {
            "aid": AID,
            "device_platform": "web",
            "version_code": VERSION_CODE,
            "pc_version": PC_VERSION,
        }
        token = ""
        try:
            resp = self.http.get(CSRF_TOKEN_URL, params=params,
                                 headers=self._headers(), timeout=BOOTSTRAP_TIMEOUT)
            self._sync_back()
            try:
                data = (resp.json() or {}).get("data") or {}
            except ValueError:
                data = {}
            token = str(data.get("passport_csrf_token") or "")
        except requests.RequestException:
            token = ""
        if not token:
            for name in CSRF_COOKIE_NAMES:
                token = self.session.cookies.get(name) or ""
                if token:
                    break
        if token:
            self._csrf = token
        return token

    def _bootstrap(self) -> None:
        """Seed ttwid/csrf cookies once per QRLogin instance."""
        if self._seeded:
            return
        try:
            self.http.get(CHAT_URL, headers=self._headers(html=True),
                          timeout=BOOTSTRAP_TIMEOUT)
            self._sync_back()
        except requests.RequestException:
            # Not fatal: /passport/web/get_qrcode/ also works cookie-less and
            # sets passport_csrf_token itself (verified).
            pass
        self._refresh_csrf()
        self._seeded = True

    # -- public API --------------------------------------------------------- #
    def create(self) -> dict:
        """Start a QR login.

        Returns {"ticket": str, "qr_png": bytes, "qr_url": str, "expires_in": int}.
        """
        self._bootstrap()
        params = self._base_params()
        params["next"] = NEXT_URL
        params["service"] = NEXT_URL
        params["scene"] = ""
        try:
            resp = self._get(GET_QRCODE_URL, params)
        except requests.Timeout as exc:
            raise AuthError("get_qrcode timed out after %.0fs" % REQUEST_TIMEOUT) from exc
        except requests.RequestException as exc:
            raise AuthError("get_qrcode transport error: %s" % exc) from exc
        if resp.status_code != 200:
            raise AuthError("get_qrcode HTTP %d: %s"
                            % (resp.status_code, (resp.text or "")[:160]))
        payload = self._json(resp)
        data = payload.get("data") or {}

        error_code = int(data.get("error_code") or 0)
        if error_code:
            # e.g. 2035 = 非法请求 (fresh csrf issued on retry)
            if error_code == 2035:
                self._refresh_csrf()
            raise AuthError("get_qrcode failed: error_code=%d %s"
                            % (error_code, data.get("description") or data.get("message") or ""))

        token = str(data.get("token") or "")
        if not token:
            raise AuthError("get_qrcode returned no token: %r" % (list(data),))

        png = _decode_data_url(str(data.get("qrcode") or ""))
        if not png:
            # A/B variant: some builds get a bare URL back and render the QR
            # client-side (`useBase64` / `parseShortUrlFn` in e00095_97.js).
            # We cannot rasterise that without a QR encoder, so fail loudly
            # instead of handing out a non-scannable blob.
            raise AuthError(
                "get_qrcode did not return a PNG data URL (qrcode=%r); "
                "the upstream switched to URL-mode QR rendering"
                % (str(data.get("qrcode") or "")[:48],))

        qr_url = str(data.get("qrcode_index_url") or "") or str(data.get("qrcode") or "")[:48]
        expire_time = int(data.get("expire_time") or 0)
        now = int(time.time())
        expires_in = expire_time - now if expire_time else DEFAULT_EXPIRES_IN
        if expires_in <= 0:
            expires_in = DEFAULT_EXPIRES_IN
        self.expires_at = float(expire_time or (now + expires_in))

        return {
            "ticket": token,
            "qr_png": png,
            "qr_url": qr_url,
            "expires_in": expires_in,
        }

    def poll(self, ticket: str) -> dict:
        """Return {"status", "message", "cookies"} for one upstream ticket check.

        status is one of pending|scanned|confirmed|expired|failed.
        """
        if not ticket:
            raise AuthError("poll() needs a ticket from create()")
        self._bootstrap()

        data, error_code, description = self._check(ticket)
        if error_code == 2035:
            # csrf token went stale (or the jar was wiped) -> refresh and retry once.
            self._refresh_csrf()
            data, error_code, description = self._check(ticket)

        status_raw = str(data.get("status") or "").strip().lower()
        cookies = self._public_cookies()

        if error_code == 2035:
            return _result("failed", "blocked by passport risk control "
                                     "(error_code=2035 非法请求, csrf token rejected)", cookies)
        if error_code == 3:
            return _result("failed", "upstream rejected the request: error_code=3 "
                                     "(缺少参数 / missing token)", cookies)
        if error_code not in (0,):
            return _result("failed", "check_qrconnect failed: error_code=%d %s"
                                     % (error_code, description or "unknown error"), cookies)

        if status_raw == "confirmed":
            if not self._harvest_session():
                # Never report "confirmed" with an unusable jar (the documented
                # contract is that "confirmed" always carries sessionid*).
                return _result("failed",
                               "phone confirmed the login but no session cookie appeared; "
                               "the jar is not usable (see docs/LOGIN.md, "
                               "'confirmed but no cookie')", cookies)
            cookies = self._public_cookies()
            who = self.session.cookies.get("sessionid", "")
            return _result("confirmed", "confirmed by phone; cookies captured "
                                        "(sessionid=%s)" % _truncate(who), cookies)

        mapped = STATUS_MAP.get(status_raw)
        if mapped == "pending":
            return _result("pending", "waiting for the phone to scan the QR", cookies)
        if mapped == "scanned":
            return _result("scanned", "QR scanned; confirm the login on the phone", cookies)
        if mapped == "expired":
            return _result("expired", "QR expired; call create() for a new one", cookies)
        if mapped == "failed":
            return _result("failed", "login %s on the phone" % status_raw, cookies)

        if not status_raw and (data.get("qrcode") or data.get("expire_time")):
            # Verified: polling an unknown/stale token returns a *fresh* QR
            # payload with no `status` field at all.
            return _result("expired", "ticket unknown or expired; upstream issued a new QR", cookies)

        # Unknown but harmless state -> keep polling (login_with_qr has a deadline).
        return _result("pending", "unrecognised upstream status %r; still polling"
                                  % (status_raw or data,), cookies)

    # -- internals ---------------------------------------------------------- #
    def _check(self, ticket: str) -> tuple[dict[str, Any], int, str]:
        params = self._base_params()
        params["next"] = NEXT_URL
        params["token"] = ticket
        try:
            resp = self._get(CHECK_QRCONNECT_URL, params)
        except requests.Timeout as exc:
            raise AuthError("check_qrconnect timed out after %.0fs" % REQUEST_TIMEOUT) from exc
        except requests.RequestException as exc:
            raise AuthError("check_qrconnect transport error: %s" % exc) from exc

        if resp.status_code != 200:
            raise AuthError("check_qrconnect HTTP %d: %s"
                            % (resp.status_code, (resp.text or "")[:160]))
        payload = self._json(resp)
        data = payload.get("data") or {}
        if not isinstance(data, dict):
            raise AuthError("check_qrconnect returned unexpected data: %r" % (data,))
        try:
            error_code = int(data.get("error_code") or 0)
        except (TypeError, ValueError):
            error_code = 0
        return data, error_code, str(data.get("description") or payload.get("message") or "")

    def _account_info(self) -> dict[str, Any]:
        """GET /passport/account/info/v2/ — also refreshes cookies on success."""
        params = self._base_params()
        try:
            resp = self._get(ACCOUNT_INFO_URL, params)
        except requests.RequestException:
            return {}
        try:
            payload = resp.json() or {}
        except ValueError:
            return {}
        data = payload.get("data") or {}
        return data if isinstance(data, dict) else {}

    def _harvest_session(self) -> bool:
        """Collect the cookie jar after a confirmed scan.

        The client only reloads the page, so the session cookies come from
        `Set-Cookie` on responses we already made; we additionally walk the
        account-info and chat endpoints so a `sessionid` handed out on a later
        hop still lands in the jar.
        """
        self._sync_back()
        if self.session.has_login():
            return True
        info = self._account_info()
        self._sync_back()
        if self.session.has_login():
            return True
        if info.get("user_id"):
            # Logged in per account/info but no session cookie name we know:
            # still nothing the API layer can use.
            return False
        try:
            self.http.get(CHAT_URL, headers=self._headers(html=True), timeout=BOOTSTRAP_TIMEOUT)
            self._sync_back()
        except requests.RequestException:
            pass
        return self.session.has_login()

    def _public_cookies(self) -> dict[str, str]:
        return {k: v for k, v in self.session.cookies.items() if v}


def _result(status: str, message: str, cookies: dict[str, str]) -> dict:
    return {"status": status, "message": message, "cookies": cookies}


# --------------------------------------------------------------------------- #
# blocking helper
# --------------------------------------------------------------------------- #
def login_with_qr(session: Session | None = None, *, on_qr: Callable | None = None,
                  timeout: float = 180.0, poll_interval: float = 1.5) -> Session:
    """Blocking QR login.  Calls ``on_qr(png_bytes, url)`` for every new QR.

    Refreshes the QR when it expires (up to ``MAX_QR_REFRESH`` times, like the
    client) and raises AuthError on timeout or refusal.
    """
    login = QRLogin(session)
    deadline = time.monotonic() + max(1.0, float(timeout))
    interval = max(0.2, float(poll_interval))
    refreshes = 0
    errors = 0
    qr: dict | None = None

    while time.monotonic() < deadline:
        if qr is None:
            qr = login.create()
            if on_qr is not None:
                on_qr(qr["qr_png"], qr["qr_url"])

        try:
            result = login.poll(qr["ticket"])
        except AuthError as exc:
            # The client keeps polling on a transport hiccup
            # (`e00095_97.js` @78620: `catch(e){ ... o() }`), so do we — but
            # only a few times in a row, so a dead network still ends the call.
            errors += 1
            if errors >= 3:
                raise
            time.sleep(min(interval, max(0.0, deadline - time.monotonic())))
            continue
        errors = 0
        status = result["status"]

        if status == "confirmed":
            return login.session

        if status == "expired":
            refreshes += 1
            if refreshes > MAX_QR_REFRESH:
                raise AuthError("QR expired %d times in a row; giving up" % (refreshes - 1))
            qr = None
            continue

        if status == "failed":
            raise AuthError("login failed: %s" % result["message"])

        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        time.sleep(min(interval, remaining))

    raise AuthError("timed out after %.0fs waiting for the QR to be confirmed" % timeout)


# --------------------------------------------------------------------------- #
# cookie import
# --------------------------------------------------------------------------- #
# "Copy as cURL" from DevTools is often the easiest export: it is the only one
# that includes HttpOnly cookies such as `sessionid`.
_CURL_COOKIE_HEADER = re.compile(r"(?:-H|--header)\s+(['\"])cookie:\s*(.*?)\1", re.I | re.S)
_CURL_COOKIE_FLAG = re.compile(r"(?:^|\s)(?:-b|--cookie)\s+(['\"])(.*?)\1", re.S)


def _cookies_from_curl(target: dict[str, str], text: str) -> int:
    """Merge cookies out of a pasted `curl ...` command. Returns how many names were added."""
    before = len(target)
    body = text.replace("\\\r\n", " ").replace("\\\n", " ")
    # "Copy as cURL (cmd)" — what Firefox/Chrome on Windows produce — escapes
    # quotes, %, &, | with a caret, so `-H ^"Cookie: a^%^7Cb^"` must be unwrapped
    # before the header regexes can see it.
    body = re.sub(r"\^(.)", r"\1", body)
    found = 0
    for rx in (_CURL_COOKIE_HEADER, _CURL_COOKIE_FLAG):
        m = rx.search(body)
        if not m:
            continue
        payload = m.group(2)
        if "=" in payload:
            _merge_cookie_string(target, payload)
            found += 1
    # Count matches, not jar growth: re-importing the same cookies into a session
    # that already holds them adds nothing, which used to look like a failure.
    return found


def looks_like_curl(text: str) -> bool:
    head = text.lstrip()[:40].lower()
    # Windows "Copy as cURL (cmd)" starts with `curl.exe`, not `curl`.
    return head.startswith(("curl ", "curl.exe ", "curl\t"))


def import_cookies(session: Session | None = None, *, cookie_string: str = "",
                   cookie_file: str = "", netscape: bool = False,
                   curl: str = "") -> Session:
    """Merge cookies from a header string, a cURL command, a JSON file or a Netscape cookies.txt.

    ``cookie_string``/``curl`` win over ``cookie_file`` when both are given; every
    format is merged into (never replacing) the existing jar.
    """
    sess = session if session is not None else Session()
    if curl:
        if not _cookies_from_curl(sess.cookies, curl):
            raise AuthError("no cookie header found in the pasted cURL command")
    if cookie_string:
        if looks_like_curl(cookie_string):
            if not _cookies_from_curl(sess.cookies, cookie_string):
                raise AuthError("the string looks like cURL but carries no cookie header")
        elif _looks_like_json(cookie_string):
            # EditThisCookie / Cookie-Editor / DevTools "Copy as JSON" /
            # Puppeteer storageState all land here
            if not _cookies_from_json_text(sess.cookies, cookie_string):
                raise AuthError(
                    "看起来是 JSON，但没有解析出 cookie。"
                    "期望 [{\"name\":..., \"value\":...}] 或 {\"cookies\":[...]}")
        elif "\t" in cookie_string and _cookies_from_tabbed(sess.cookies, cookie_string):
            # some extensions emit `name<TAB>value`
            pass
        elif _looks_like_netscape(cookie_string):
            if not _cookies_from_netscape(sess.cookies, cookie_string):
                raise AuthError("看起来是 Netscape cookies.txt，但没有解析出 cookie")
        else:
            _merge_cookie_string(sess.cookies, cookie_string)

    if cookie_file:
        path = Path(cookie_file).expanduser()
        if not path.exists():
            raise AuthError("cookie file not found: %s" % path)
        text = path.read_text(encoding="utf-8-sig", errors="replace")
        use_netscape = netscape or _looks_like_netscape(text)
        if use_netscape:
            if not _looks_like_netscape(text):
                raise AuthError("cookie file %s is not a Netscape cookies.txt" % path)
            if not _cookies_from_netscape(sess.cookies, text):
                raise AuthError("no cookies parsed from Netscape file %s" % path)
        else:
            stripped = text.strip()
            if looks_like_curl(stripped):
                if not _cookies_from_curl(sess.cookies, stripped):
                    raise AuthError("cURL file %s carries no cookie header "
                                    "(use 'Copy as cURL' from the Network tab)" % path)
            elif stripped[:1] in ("{", "["):
                try:
                    obj = json.loads(stripped)
                except ValueError as exc:
                    raise AuthError("invalid JSON cookie file %s: %s" % (path, exc)) from exc
                before = dict(sess.cookies)
                if isinstance(obj, dict):
                    # A full session dump also carries the device identity.
                    if isinstance(obj.get("device_id"), str) and obj["device_id"]:
                        sess.device_id = obj["device_id"]
                    if isinstance(obj.get("tea_uuid"), str) and obj["tea_uuid"]:
                        sess.tea_uuid = obj["tea_uuid"]
                _cookies_from_mapping(sess.cookies, obj)
                if sess.cookies == before:
                    raise AuthError("no cookies found in JSON file %s" % path)
            else:
                _merge_cookie_string(sess.cookies, stripped)

    sess.cookies.pop("", None)
    if not sess.cookies:
        raise AuthError("no cookies imported (give cookie_string, cookie_file, or both)")
    return sess
