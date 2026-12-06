"""Phone + SMS login using the client's own passport routes and `type` values.

Corrected against the bundle (`e00092_94.js`, module surface `o.oO` / `o.P0`):

    SEND_MOBILE_CODE    /passport/send_activation_code/       (+ /v2/)
    CHECK_MOBILE_CODE   /passport/check_activation_code/
    SMS_LOGIN           /passport/quick_login/                (+ /v2/)
    CHECK_LOGIN         /passport/check_login/
    AUTH_LOGIN          /passport/auth/login/
    BIND_WITH_MOBILE_LOGIN  /passport/auth/bind_with_mobile_login/

Three distinct `type` values are in use, and picking the wrong one is not a
cosmetic mistake — it changes which upstream flow runs:

    type 7   login send-code  + SMS_LOGIN        (existing account)
    type 34  not-logged-in send-code + CHECK_MOBILE_CODE
    type 1   verifyMobile

`encryptParams` is identity by default in the shipped build
(`this.encryptParams = (e, t) => e`), so no encryption layer is needed.

Known gate
----------
Every SMS route currently answers ``16 该应用无权限`` for the desktop aid
(497858) — and for five other aid values — while ``/passport/web/get_qrcode/``
answers ``22 非法应用`` only when that aid is present. So the routes and the
`type` values above are right, but the *application identity* the desktop client
uses is not accepted for the SMS flow. That is a server-side allowlist, not a
parameter we can invent; the supported path remains cookie import.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

import requests

from . import params
from .session import Session

BASE = params.BASE_URL

# --------------------------------------------------------------------------- #
# The routes the desktop client actually uses.
#
# Dumped from the passport module's own table (biz.pak entry e00092_94, module
# `sR`), which begins:
#
#     n = "/passport/web"
#     s = { SEND_MOBILE_CODE: `${n}/send_code/`, SMS_LOGIN: `${n}/sms_login/`, ... }
#
# Verified live: with these paths the server stops answering 16/4 and starts
# answering real validation errors (1003 手机号错误, 1017 校验码不能为空,
# 1002 手机号为空) — i.e. the route and parameters are correct and only the
# supplied values were fake.
#
# `type` (from the same module):
#     7  login send-code / sms login   (desktop dialog)
#     34 not-logged-in send-code
#     1  verify mobile
ROUTES = {
    "send_code": "/passport/web/send_code/",
    "sms_login": "/passport/web/sms_login/",
    "sms_login_only": "/passport/web/sms_login_only/",
    "sms_login_continue": "/passport/web/sms_login_continue/",
    "check_code": "/passport/web/mobile/check_code/",
    "validate_code": "/passport/web/validate_code/",
    "check_login": "/passport/account/info/v2/",
    "csrf": "/passport/safe/csrf_token",
}

# Which `type` belongs to which flow (see module docstring).
TYPE_LOGIN_SEND = 7
TYPE_ANON_SEND = 34
TYPE_VERIFY_MOBILE = 1

BROWSER_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/147.0.0.0 Safari/537.36")


def mobile_variants(raw: str) -> list[str]:
    """Ways the client may encode a phone number, most likely first.

    The passport UI has a country-code selector and its error context does
    ``country_code: e.split(" ")?.[0]`` — i.e. the value it posts is
    ``"<country> <number>"``, not a bare 11-digit string. So try both, and let the
    server's verdict decide (1003 手机号错误 means "this string is not a phone").
    """
    digits = "".join(ch for ch in (raw or "") if ch.isdigit())
    if not digits:
        return []
    out: list[str] = []
    if len(digits) == 11:                      # mainland mobile
        out += ["+86 " + digits, digits, "+86" + digits]
    elif digits.startswith("86") and len(digits) == 13:
        out += ["+86 " + digits[2:], digits[2:], "+" + digits]
    else:
        out += [digits, "+" + digits]
    # dedupe, keep order
    seen: set[str] = set()
    return [v for v in out if not (v in seen or seen.add(v))]


class LoginError(RuntimeError):
    def __init__(self, message: str, *, code: int = 0, hint: str = "") -> None:
        super().__init__(message)
        self.code = code
        self.hint = hint


@dataclass
class SmsLogin:
    """Client-shaped SMS login. Call `start`, then `submit`."""

    session: Session = field(default_factory=Session)
    http: requests.Session = field(default_factory=requests.Session)
    # the exact string the server accepted in start(); submit() reuses it so the
    # two calls cannot disagree about the number's encoding
    mobile: str = field(default="")

    def __post_init__(self) -> None:
        self.http.headers.update({
            "User-Agent": BROWSER_UA,
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": "zh-CN,zh;q=0.9",
            "Content-Type": "application/json; encoding=utf-8",
            "Referer": BASE + "/chat/",
            "Origin": BASE,
        })
        if self.session.cookies:
            self.http.cookies.update(self.session.cookies)

    # -- plumbing ---------------------------------------------------------- #
    def _query(self) -> dict[str, str]:
        q = {k: str(v) for k, v in params.common_params(self.session).items()}
        # passport rejects the desktop real_aid with 22 非法应用
        q.pop("real_aid", None)
        return q

    def _csrf(self) -> str:
        token = self.session.cookies.get("passport_csrf_token") or ""
        if token:
            return token
        try:
            r = self.http.get(BASE + ROUTES["csrf"], params=self._query(), timeout=20)
            data = r.json().get("data") or {}
            token = data.get("passport_csrf_token") or ""
        except Exception:
            token = ""
        if token:
            self.session.cookies["passport_csrf_token"] = token
            self.http.cookies.set("passport_csrf_token", token, domain=".doubao.com")
        return token

    def _post(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        csrf = self._csrf()
        headers = {"x-tt-passport-csrf-token": csrf} if csrf else {}
        r = self.http.post(BASE + path, params=self._query(), headers=headers,
                           data=json.dumps(body).encode(), timeout=30)
        try:
            return r.json()
        except ValueError:
            return {"_raw": (r.text or "")[:300]}

    @staticmethod
    def _verdict(payload: dict[str, Any]) -> tuple[int, str]:
        data = payload.get("data")
        if isinstance(data, dict):
            return int(data.get("error_code") or 0), str(data.get("description") or "")
        return int(payload.get("error_code") or 0), str(payload.get("message") or "")

    # -- flow -------------------------------------------------------------- #
    def start(self, mobile: str, *, existing_account: bool = True) -> dict[str, Any]:
        """Ask for an SMS. `existing_account` selects type 7 vs type 34.

        Tries the plausible encodings of the number (see `mobile_variants`) and
        accepts the first one the server does not call invalid. A wrong encoding
        answers 1003 手机号错误, which is a *format* verdict, not a rejection of
        the route — so it is safe to retry with another encoding.
        """
        variants = mobile_variants(mobile)
        if not variants:
            raise LoginError("手机号要 11 位数字")
        if len("".join(ch for ch in mobile if ch.isdigit())) != 11 \
                and "".join(ch for ch in mobile if ch.isdigit())[:2] != "86":
            raise LoginError("手机号要 11 位数字")

        last: dict[str, Any] = {}
        for candidate in variants:
            body = {"mobile": candidate,
                    "type": TYPE_LOGIN_SEND if existing_account else TYPE_ANON_SEND}
            payload = self._post(ROUTES["send_code"], body)
            code, desc = self._verdict(payload)
            last = {"code": code, "message": desc, "mobile": candidate}

            if code in (1002, 1003):
                continue                      # wrong encoding; try the next shape
            if code == 1105:
                data = payload.get("data") or {}
                self.mobile = candidate
                return {"stage": "captcha", "code": code, "message": desc,
                        "decision": data.get("verify_center_decision_conf", ""),
                        "verify_ticket": data.get("verify_ticket", "")}
            if code == 0:
                self.mobile = candidate
                return {"stage": "sent", "code": 0, "message": desc or "验证码已发送",
                        "mobile": candidate}
            if code == 16:
                raise LoginError(
                    "%s (error_code=16)" % (desc or "该应用无权限"), code=code,
                    hint="wrong route: the desktop client uses /passport/web/send_code/")
            raise LoginError("%s (error_code=%s)" % (desc or "发送失败", code), code=code)

        # every encoding was judged invalid
        raise LoginError(
            "%s (error_code=%s)" % (last.get("message") or "手机号无效", last.get("code")),
            code=int(last.get("code") or 0),
            hint="upstream rejected every encoding of this number (%s). Check the "
                 "digits are right and that the account can log in on doubao.com."
                 % ", ".join(v[:3] + "…" for v in variants))

    def submit(self, mobile: str, code: str) -> Session:
        """Exchange the SMS code for a session.

        Uses the encoding that `start()` got accepted, so the pair of calls agrees.
        """
        candidates = [self.mobile] if self.mobile else mobile_variants(mobile)
        last_err = 0
        last_desc = ""
        for candidate in candidates:
            payload = self._post(ROUTES["sms_login"],
                                 {"mobile": candidate, "code": code.strip(),
                                  "type": TYPE_LOGIN_SEND})
            err, desc = self._verdict(payload)
            if err in (1002, 1003):
                last_err, last_desc = err, desc
                continue                     # try the next encoding
            if err:
                raise LoginError("%s (error_code=%s)" % (desc or "登录失败", err),
                                 code=err)
            self.session.cookies.update(
                {c.name: c.value for c in self.http.cookies
                 if (c.domain or "").lstrip(".").endswith("doubao.com")})
            if not self.session.has_login():
                raise LoginError(
                    "登录接口返回成功，但没有拿到 sessionid",
                    hint="the response may require a second verification step "
                         "(sms_login_continue / MFA)")
            return self.session
        raise LoginError("%s (error_code=%s)" % (last_desc or "登录失败", last_err),
                         code=last_err,
                         hint="the server did not accept the number in any format; "
                              "confirm the code was requested for this same number")
