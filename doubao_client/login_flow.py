"""Phone + SMS login for a *headless server*, with the slider solved by a human.

The problem this solves
-----------------------
`/passport/open/send_code` refuses to send an SMS until a slide captcha is
solved (error 1105). A container cannot solve it, and shouldn't: it is the
vendor's anti-automation control. But a *human* solves it in one second.

So the work is split:

    server (Docker, headless)          human's browser
    -------------------------          ---------------
    POST send_code  -> 1105 + decision
    keep the attempt
    serve /login  ------------------->  load secsdk captcha.js
                                        render the slider
                                        drag it -> ticket
    POST /login/verify  <-------------  ticket
    POST send_code with verify_ticket -> SMS goes out
    serve "enter the code" <---------->  types the 6 digits
    POST /login/code  <---------------  code
    validate_code -> Set-Cookie sessionid
    save .doubao_session.json

Nothing is installed on the user's machine; the session ends up on the server.

Provenance
----------
* endpoints: ``recon/bizpak/e00128_130.js`` (passport service wrapper) and
  ``e00092_94.js`` (request builder: `verify_ticket` is an ordinary body field
  next to `mobile`/`sms_code`).
* captcha SDK: ``e02267_2272.js`` hard-codes
  ``cdn: .../secsdk-captcha/cn2/2.21.2/captcha.js``, ``serverHost:
  https://verify.snssdk.com``. The 1105 body carries the complete
  ``verify_center_decision_conf`` for that SDK.
"""

from __future__ import annotations

import json
import threading
import time
from dataclasses import dataclass, field
from typing import Any

import requests

from . import params
from .session import Session

SEND_CODE = "/passport/open/send_code"
VALIDATE_CODE = "/passport/mobile/validate_code/"
CSRF = "/passport/safe/csrf_token/"

BROWSER_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/147.0.0.0 Safari/537.36"
)

# From the client bundle (see module docstring): the vendor captcha widget.
CAPTCHA_CDN = ("https://lf-cdn-tos.bytescm.com/obj/static/secsdk-captcha/"
               "cn2/2.21.2/captcha.js")

ATTEMPT_TTL = 600.0


class LoginError(RuntimeError):
    pass


@dataclass
class Attempt:
    """One in-flight login."""

    mobile: str = ""
    verify_conf: str = ""      # verify_center_decision_conf, verbatim
    verify_ticket: str = ""    # ticket handed out with the challenge
    solved_ticket: str = ""    # ticket produced by the human's slider
    stage: str = "new"         # new -> captcha -> sent -> done
    message: str = ""
    created: float = field(default_factory=time.time)
    session: Session | None = None

    def expired(self) -> bool:
        return time.time() - self.created > ATTEMPT_TTL


class LoginFlow:
    """Server-side half of the login. One instance per process is enough."""

    def __init__(self, session: Session | None = None) -> None:
        self.session = session or Session.load()
        self.http = requests.Session()
        self.http.headers.update({
            "User-Agent": BROWSER_UA,
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": "zh-CN,zh;q=0.9",
            "Referer": params.BASE_URL + "/chat/",
            "Origin": params.BASE_URL,
        })
        self.attempt = Attempt()
        self._lock = threading.Lock()

    # -- plumbing ----------------------------------------------------------- #
    def _query(self) -> dict[str, str]:
        q = {k: str(v) for k, v in params.common_params(self.session).items()}
        # passport answers 22 (非法应用) when real_aid is present
        q.pop("real_aid", None)
        return q

    def bootstrap(self) -> None:
        """Seed cookies + csrf. Cheap and idempotent."""
        if not self.session.cookies.get("ttwid"):
            self.http.get(params.BASE_URL + "/chat/", timeout=25)
            self.session.cookies.update({c.name: c.value for c in self.http.cookies})
        self.http.cookies.update(self.session.cookies)
        if not self.session.cookies.get("passport_csrf_token"):
            r = self.http.get(params.BASE_URL + CSRF, params=self._query(), timeout=20)
            try:
                token = (r.json().get("data") or {}).get("passport_csrf_token") or ""
            except Exception:
                token = ""
            if token:
                self.session.cookies["passport_csrf_token"] = token
        csrf = self.session.cookies.get("passport_csrf_token") or ""
        if csrf:
            self.http.headers["x-tt-passport-csrf-token"] = csrf
        self.http.cookies.update(self.session.cookies)

    def _post(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        r = self.http.post(params.BASE_URL + path, params=self._query(), json=body, timeout=25)
        try:
            return r.json()
        except ValueError:
            raise LoginError("upstream returned %s: %s" % (r.status_code, (r.text or "")[:200]))

    # -- stage 1: ask for an SMS -------------------------------------------- #
    def start(self, mobile: str) -> dict[str, Any]:
        """Trigger the SMS. Returns either {'stage': 'captcha', ...} or {'stage': 'sent'}."""
        mobile = (mobile or "").strip()
        if not (mobile.isdigit() and len(mobile) == 11):
            raise LoginError("手机号要 11 位数字")
        with self._lock:
            self.bootstrap()
            data = self._post(SEND_CODE, {"type": 27, "mobile": mobile, "is6Digits": 1})
            payload = data.get("data") or {}
            code = payload.get("error_code") or 0

            if code == 1105:
                conf = payload.get("verify_center_decision_conf") or ""
                self.attempt = Attempt(
                    mobile=mobile, verify_conf=conf,
                    verify_ticket=payload.get("verify_ticket") or "",
                    stage="captcha", message=payload.get("description") or "需要滑块验证")
                return {"stage": "captcha", "message": self.attempt.message,
                        "attempt": self._public()}

            if code:
                raise LoginError("%s (error_code=%s)" % (
                    payload.get("description") or data.get("message") or "发送失败", code))

            self.attempt = Attempt(mobile=mobile, stage="sent",
                                   message=payload.get("description") or "验证码已发送")
            return {"stage": "sent", "message": self.attempt.message,
                    "attempt": self._public()}

    # -- stage 2: the human solved the slider -------------------------------- #
    def solve(self, ticket: str) -> dict[str, Any]:
        """Retry send_code with the ticket produced by the captcha widget."""
        ticket = (ticket or "").strip()
        if not ticket:
            raise LoginError("缺少 verify_ticket")
        with self._lock:
            if self.attempt.expired() or not self.attempt.mobile:
                raise LoginError("这次登录尝试已过期，请重新输入手机号")
            self.attempt.solved_ticket = ticket
            data = self._post(SEND_CODE, {
                "type": 27, "mobile": self.attempt.mobile,
                "is6Digits": 1, "verify_ticket": ticket,
            })
            payload = data.get("data") or {}
            code = payload.get("error_code") or 0
            if code == 1105:
                # the challenge was refused: hand out a fresh one
                self.attempt.verify_conf = payload.get("verify_center_decision_conf") or ""
                self.attempt.verify_ticket = payload.get("verify_ticket") or ""
                self.attempt.message = payload.get("description") or "滑块未通过，请重试"
                return {"stage": "captcha", "message": self.attempt.message,
                        "attempt": self._public()}
            if code:
                raise LoginError("%s (error_code=%s)" % (
                    payload.get("description") or "发送失败", code))
            self.attempt.stage = "sent"
            self.attempt.message = "验证码已发送"
            return {"stage": "sent", "message": self.attempt.message,
                    "attempt": self._public()}

    # -- stage 3: the 6-digit code ------------------------------------------ #
    def submit_code(self, code: str) -> dict[str, Any]:
        code = (code or "").strip()
        if not code.isdigit():
            raise LoginError("验证码应是数字")
        with self._lock:
            if not self.attempt.mobile:
                raise LoginError("请先输入手机号并获取验证码")
            body: dict[str, Any] = {"type": 27, "code": code, "mobile": self.attempt.mobile}
            if self.attempt.solved_ticket:
                body["verify_ticket"] = self.attempt.solved_ticket
            data = self._post(VALIDATE_CODE, body)
            payload = data.get("data") or {}
            err = payload.get("error_code") or 0
            if err:
                raise LoginError("%s (error_code=%s)" % (
                    payload.get("description") or "验证失败", err))

            # cookies for doubao.com arrived on this response
            self.session.cookies.update({
                c.name: c.value for c in self.http.cookies
                if (c.domain or "").lstrip(".").endswith("doubao.com")
            })
            if not self.session.has_login():
                raise LoginError(
                    "验证通过但没拿到 sessionid（上游可能要求额外的二次验证）")
            self.attempt.stage = "done"
            self.attempt.session = self.session
            return {"stage": "done", "message": "登录成功",
                    "cookies": sorted(self.session.cookies)}

    # -- helpers ------------------------------------------------------------ #
    def _public(self) -> dict[str, Any]:
        return {
            "mobile_masked": (self.attempt.mobile[:3] + "****" + self.attempt.mobile[-4:]
                              if len(self.attempt.mobile) == 11 else ""),
            "stage": self.attempt.stage,
            "verify_conf": self.attempt.verify_conf,
            "captcha_cdn": CAPTCHA_CDN,
        }
