"""HTTP client for the Doubao desktop protocol.

No browser, no Playwright: plain HTTP + the client's own signing SDK (see
``signer.py``). The wire format is the file:// side of the desktop client, i.e.
``POST https://www.doubao.com/samantha/chat/completion`` with desktop query
parameters and an SSE response.
"""

from __future__ import annotations

import json
import os
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Iterable, Iterator

import requests

from . import params, protocol
from .session import Session
from .signer import Signature, Signer, SignerUnavailable

RISK_CONTROL_CODES = {710022002, 710022004, 710022001}
NOT_LOGGED_IN_CODES = {710012000, 710012001, 1000001}
# The upstream answers `Invalid User ID` when the ttwid identity is missing or
# stale; unlike a real auth failure this is recoverable by re-bootstrapping.
STALE_IDENTITY_CODES = {710012000, 710012001}


TTWID_REGISTER = "https://ttwid.bytedance.com/ttwid/union/register/"
BOOTSTRAP_PAGE = params.BASE_URL + "/chat/"


class DoubaoError(RuntimeError):
    def __init__(self, message: str, *, code: int = 0, kind: str = "error",
                 upstream: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.kind = kind
        self.upstream = upstream or {}


class NotLoggedIn(DoubaoError):
    def __init__(self, message: str = "not logged in", **kw: Any) -> None:
        super().__init__(message, kind="not_logged_in", **kw)


class RiskControl(DoubaoError):
    def __init__(self, message: str = "risk control triggered", **kw: Any) -> None:
        super().__init__(message, kind="risk_control", **kw)


def _iter_lines_utf8(resp: "requests.Response") -> Iterator[str]:
    """Line iterator that decodes the body as UTF-8 regardless of headers."""
    buf = b""
    for chunk in resp.iter_content(chunk_size=None):
        if not chunk:
            continue
        buf += chunk
        while b"\n" in buf:
            line, buf = buf.split(b"\n", 1)
            yield line.rstrip(b"\r").decode("utf-8", "replace")
    if buf:
        yield buf.decode("utf-8", "replace")


@dataclass
class ChatResult:
    text: str = ""
    thinking: str = ""
    conversation_id: str = ""
    content_type: str = ""
    meta: dict[str, Any] = field(default_factory=dict)
    usage: dict[str, int] = field(default_factory=dict)


class DoubaoClient:
    def __init__(self, session: Session | None = None, *, signer: Signer | None = None,
                 timeout: float = 120.0, sign_mode: str | None = None) -> None:
        self.session = session or Session.load()
        self.signer = signer
        self.timeout = timeout
        # "client" = sign with the vendor SDK, "none" = unsigned (debugging)
        self.sign_mode = (sign_mode or os.environ.get("DOUBAO_SIGN_MODE") or "client").lower()
        # Upstream answers 710022002 for bursts (risk control), so keep a floor
        # between requests. Measured: a handful of calls back-to-back trips it.
        self.min_interval = float(os.environ.get("DOUBAO_MIN_INTERVAL", "1.0"))
        self._last_call = 0.0
        self._throttle_lock = threading.Lock()
        self.http = requests.Session()
        self.http.headers.update(params.common_headers(self.session))
        if self.session.cookies:
            self.http.cookies.update(self.session.cookies)
        self.last_error: DoubaoError | None = None

    # ------------------------------------------------------------------ #
    # plumbing
    # ------------------------------------------------------------------ #
    def close(self) -> None:
        self.http.close()

    # ------------------------------------------------------------------ #
    # identity bootstrap
    # ------------------------------------------------------------------ #
    def bootstrap(self, force: bool = False) -> dict[str, str]:
        """Make sure the jar holds a `ttwid` issued by doubao itself.

        A signed request without a valid `ttwid` is answered with
        ``710012000 Invalid User ID`` -- the ttwid *is* the anonymous identity.
        Note: a ttwid from the generic union-register endpoint is **not**
        accepted by doubao; only the one set while loading the chat page works.
        """
        if self.session.cookies.get("ttwid") and not force:
            return self.session.cookies
        if force:
            self.session.cookies.pop("ttwid", None)

        try:
            self.http.get(BOOTSTRAP_PAGE, timeout=25)
            self.session.cookies.update({c.name: c.value for c in self.http.cookies})
        except Exception:
            pass
        if self.session.cookies.get("ttwid"):
            self.session.save()
            return self.session.cookies

        # Fallback: the union register endpoint (works for other bytedance
        # services; kept for non-doubao hosts / degraded networks).
        try:
            r = self.http.post(TTWID_REGISTER, json={
                "region": "cn",
                "aid": int(params.AID),
                "needFid": False,
                "service": "www.doubao.com",
                "migrate_info": {"ticket": "", "source": "node"},
                "cbUrlProtocol": "https",
                "union": True,
            }, timeout=15)
            if r.status_code == 200:
                self.session.cookies.update({c.name: c.value for c in self.http.cookies})
                self.session.save()
        except Exception:
            pass
        return self.session.cookies

    def __enter__(self) -> "DoubaoClient":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def _signed(self, path: str, body: str = "", method: str = "POST",
                extra: dict[str, str] | None = None) -> tuple[str, dict[str, str]]:
        q = dict(params.common_params(self.session))
        if extra:
            q.update(extra)
        headers: dict[str, str] = {}
        if self.sign_mode != "none":
            if self.signer is None:
                self.signer = Signer()
            url_for_sign = path + "?" + "&".join("%s=%s" % (k, v) for k, v in q.items())
            try:
                sig: Signature = self.signer.sign(
                    url_for_sign, body=body, method=method,
                    ttwid=self.session.cookies.get("ttwid", ""),
                )
                for k, v in sig.headers.items():
                    if k.lower() in ("x-bogus", "x-ms-stub", "x-gnarly"):
                        headers[k] = v
                    elif k.lower() in ("a_bogus", "mstoken"):
                        q[k] = v
                if sig.headers.get("referer"):
                    headers["Referer"] = sig.headers["referer"]
            except SignerUnavailable:
                if self.sign_mode == "client":  # required mode -> propagate
                    raise
        url = params.BASE_URL + path + "?" + "&".join("%s=%s" % (k, v) for k, v in q.items())
        return url, headers

    def _throttle(self) -> None:
        if self.min_interval <= 0:
            return
        with self._throttle_lock:
            wait = self.min_interval - (time.time() - self._last_call)
            if wait > 0:
                time.sleep(wait)
            self._last_call = time.time()

    def _stream(self, path: str, body: dict[str, Any]) -> Iterator[protocol.StreamEvent]:
        raw = json.dumps(body, ensure_ascii=False)
        for attempt in (0, 1):
            if attempt:
                self.bootstrap(force=True)   # stale identity -> fetch a fresh one
            else:
                self.bootstrap()
            self._throttle()
            url, headers = self._signed(path, raw)
            resp = self.http.post(url, data=raw.encode("utf-8"), headers=headers,
                                  timeout=self.timeout, stream=True)
            ctype = resp.headers.get("content-type", "")
            if "text/event-stream" not in ctype:
                text = resp.text[:1500]
                resp.close()
                self.last_error = self._raise_for(resp.status_code, text)
                raise self.last_error

            retry = False
            try:
                for frame in protocol.iter_sse_frames(_iter_lines_utf8(resp)):
                    ev = protocol.decode_event(frame)
                    if ev.error_code:
                        if ev.error_code in STALE_IDENTITY_CODES and attempt == 0:
                            retry = True
                            break
                        self.last_error = self._raise_for(
                            200, ev.error_message or json.dumps(ev.payload, ensure_ascii=False),
                            code=ev.error_code)
                        raise self.last_error
                    yield ev
                    if ev.is_final:
                        break
            finally:
                resp.close()
            if not retry:
                return
            self.session.cookies.pop("ttwid", None)

    @staticmethod
    def _raise_for(status: int, text: str, code: int = 0) -> DoubaoError:
        if not code:
            try:
                data = json.loads(text)
                if isinstance(data, dict):
                    code = int(data.get("code") or data.get("error_code") or 0)
            except Exception:
                pass
        if status == 401 or code in NOT_LOGGED_IN_CODES:
            return NotLoggedIn("upstream says the session is not logged in (code %s)" % (code or status),
                               code=code, upstream={"status": status, "body": text})
        if code in RISK_CONTROL_CODES:
            return RiskControl("doubao risk control rejected the request (code %s)" % code,
                               code=code, upstream={"status": status, "body": text})
        return DoubaoError("upstream error (HTTP %s, code %s): %s" % (status, code, text[:400]),
                           code=code, upstream={"status": status, "body": text})

    # ------------------------------------------------------------------ #
    # chat
    # ------------------------------------------------------------------ #
    def chat_stream(self, text: str, *, need_deep_think: int = 0,
                    images: Iterable[dict[str, Any]] = (), files: Iterable[dict[str, Any]] = (),
                    conversation_id: str = "", bot_id: str = "") -> Iterator[protocol.StreamEvent]:
        body = protocol.chat_body(text, need_deep_think=need_deep_think, images=images,
                                  files=files, conversation_id=conversation_id, bot_id=bot_id)
        return self._stream(params.CHAT_PATH, body)

    def chat(self, text: str, **kw: Any) -> ChatResult:
        out = ChatResult()
        texts: list[str] = []
        thinks: list[str] = []
        for ev in self.chat_stream(text, **kw):
            if ev.text:
                texts.append(ev.text)
            if ev.think:
                thinks.append(ev.think)
            if ev.conversation_id:
                out.conversation_id = ev.conversation_id
            if ev.event_type == int(protocol.EventType.VERBOSE) and isinstance(ev.payload, dict):
                out.meta.update(ev.payload)
            if ev.content_type:
                out.content_type = str(ev.content_type)
        out.text = "".join(texts)
        out.thinking = "".join(thinks)
        return out

    # ------------------------------------------------------------------ #
    # session health
    # ------------------------------------------------------------------ #
    def health(self) -> dict[str, Any]:
        info: dict[str, Any] = {
            "logged_in": self.session.has_login(),
            "device_id": self.session.device_id,
            "cookies": sorted(self.session.cookies),
            "sign_mode": self.sign_mode,
        }
        if not self.session.has_login():
            info["problem"] = "no sessionid cookie; run `python -m doubao_client login`"
            return info
        try:
            result = self.chat("hi", need_deep_think=0)
            info.update({"alive": True, "sample": result.text[:80]})
        except DoubaoError as e:
            info.update({"alive": False, "error_kind": e.kind, "error": str(e)[:300]})
        return info
