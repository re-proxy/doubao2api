"""HTTP client for the Doubao desktop protocol.

Uses the client's real chat endpoint (``/chat/completion``, see
``im_protocol.py``). The older ``/samantha/chat/completion`` path is still
reachable via ``legacy=True`` for comparison, but it cannot do multi-turn or
reasoning — it is kept only so old callers do not break silently.
"""

from __future__ import annotations

import json
import os
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Iterable, Iterator

import requests

from . import block_protocol as bp
from . import im_protocol as im
from . import media as media
from . import params, protocol
from .session import Session
from .signer import Signature, Signer, SignerUnavailable

RISK_CONTROL_CODES = {710022002, 710022004, 710022001}
# 710022004 is not a burst limit: the account itself is being asked for a human
# check (the same code the original doubao2api project tracks as "needs captcha").
CAPTCHA_CODES = {710022004}
NOT_LOGGED_IN_CODES = {710012000, 710012001, 1000001}
# The upstream answers `Invalid User ID` when the ttwid identity is missing or
# stale; unlike a real auth failure this is recoverable by re-bootstrapping.
STALE_IDENTITY_CODES = {710012000, 710012001}
BAD_REQUEST_CODES = {710020202}

# Codes that LOOK like risk control but are really an expired session, seen when the
# request carries query parameters the upstream rejects before it checks auth.
#
# Measured 2026-12-13: with an expired cookie jar, /chat/completion answers
# 710022004 (no params), 710022002 (minimal params) or 710012001 (with params);
# reading only the numeric code produced a wrong "account throttled, waiting does
# not help" diagnosis. The raw JSON body always says which case it is, so the
# classifier consults the body text, not just the number.
EXPIRY_MASQUERADE_CODES = {710022002, 710022004}
EXPIRY_MARKERS = ("登录已过期", "login invalid", "重新登录")


class DoubaoError(RuntimeError):
    """A failure the caller can act on.

    `kind` is a stable machine-readable class; `hint` is what a human should do
    next. Every raise site fills both, because the interesting failure modes here
    look alike from the outside: a stale signature SDK and a rate limit are both
    "710022002" to the upstream, but they need opposite responses.
    """

    def __init__(self, message: str, *, code: int = 0, kind: str = "error",
                 hint: str = "", upstream: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.kind = kind
        self.hint = hint
        self.upstream = upstream or {}

    def as_dict(self) -> dict[str, Any]:
        return {"type": self.kind, "code": self.code,
                "message": str(self), "hint": self.hint}


class NotLoggedIn(DoubaoError):
    def __init__(self, message: str = "not logged in", **kw: Any) -> None:
        kw.setdefault("kind", "not_logged_in")
        kw.setdefault("hint", "open the login page (python -m doubao_client serve, "
                              "then /login) or import cookies")
        super().__init__(message, **kw)


class RiskControl(DoubaoError):
    def __init__(self, message: str = "risk control triggered", **kw: Any) -> None:
        kw.setdefault("kind", "risk_control")
        super().__init__(message, **kw)


class SignerBroken(DoubaoError):
    def __init__(self, message: str = "signing sidecar unavailable", **kw: Any) -> None:
        kw.setdefault("kind", "signer_broken")
        kw.setdefault("hint", "run: python -m doubao_client doctor")
        super().__init__(message, **kw)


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
    suggestions: list[str] = field(default_factory=list)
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
        # Failure bookkeeping, used to tell a burst limit apart from a stale SDK.
        self._total = 0
        self._consecutive_failures = 0
        self._last_success = 0.0
        self.http = requests.Session()
        self.http.headers.update(params.common_headers(self.session))
        if self.session.cookies:
            self.http.cookies.update(self.session.cookies)
        self.last_error: DoubaoError | None = None
        self.last_conversation_id = ""
        # negotiated by the server (VERSION event), 0 until known
        self.proto_version = 0

    # ------------------------------------------------------------------ #
    # plumbing
    # ------------------------------------------------------------------ #
    def close(self) -> None:
        self.http.close()

    def __enter__(self) -> "DoubaoClient":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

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
            self.http.get(params.BOOTSTRAP_PAGE, timeout=25)
            self.session.cookies.update({c.name: c.value for c in self.http.cookies})
        except Exception:
            pass
        if self.session.cookies.get("ttwid"):
            self.session.save()
            return self.session.cookies

        try:
            r = self.http.post(params.TTWID_REGISTER, json={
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

    # ------------------------------------------------------------------ #
    # chat (the real endpoint)
    # ------------------------------------------------------------------ #
    def chat_stream(self, text: str, *, need_deep_think: int = 0,
                    images: Iterable[dict[str, Any]] = (), files: Iterable[dict[str, Any]] = (),
                    conversation_id: str = "", bot_id: str = "",
                    history: Iterable[tuple[str, str]] = (),
                    proto_version: int = 0,
                    legacy: bool = False) -> Iterator[im.Delta]:
        """Stream one turn.

        ``proto_version`` asks the server for a stream generation:
          0 = whatever the server announces (negotiated from a VERSION event)
          1 = flat text deltas
          2 = block list (this is what carries reasoning / search / suggestions)

        In block mode the yielded items are :class:`block_protocol.BlockDelta`
        (they have ``think``); in flat mode they are :class:`im_protocol.Delta`.
        Callers should read attributes defensively — the HTTP layer does.
        """
        if legacy:
            yield from self._legacy_stream(text, need_deep_think=need_deep_think,
                                           images=images, files=files,
                                           conversation_id=conversation_id, bot_id=bot_id)
            return

        body = im.chat_body(text, conversation_id=conversation_id,
                            bot_id=bot_id or im.DEFAULT_BOT_ID,
                            need_deep_think=need_deep_think,
                            images=images, files=files, history=history)
        if proto_version:
            body["option"]["proto_version"] = int(proto_version)
        raw = json.dumps(body, ensure_ascii=False)
        self._total += 1
        self._throttle()
        self.bootstrap()
        try:
            url, headers = self._signed(im.CHAT_PATH, raw)
        except SignerUnavailable as e:
            raise SignerBroken("cannot sign the request: %s" % e) from e
        url = url.replace("?", "?tz_name=Asia%2FShanghai&", 1)
        headers.update({"Content-Type": "application/json; encoding=utf-8",
                        "Agw-Js-Conv": "str"})

        resp = self.http.post(url, data=raw.encode("utf-8"), headers=headers,
                              timeout=self.timeout, stream=True)
        if "event-stream" not in (resp.headers.get("content-type") or ""):
            detail = (resp.text or "")[:800]
            resp.close()
            raise self._raise_for(resp.status_code, detail)

        try:
            version = 0
            for frame in im.iter_frames(resp):
                # The client learns the stream generation from the stream itself
                # (a VERSION event) and switches its decoder from then on.
                if frame.get("proto_version") is not None:
                    try:
                        version = int(frame["proto_version"])
                    except Exception:
                        version = 0
                    self.proto_version = version
                    yield bp.BlockDelta(kind="version", proto_version=version, raw=frame)
                    continue

                if version == int(bp.ProtoVersion.BLOCK) or bp._blocks_of(frame):
                    delta_b = bp.decode_block_frame(frame, version)
                    if delta_b.kind == "error":
                        err = self._raise_for(200, delta_b.error_message,
                                              code=delta_b.error_code)
                        self.last_error = err
                        raise err
                    if delta_b.conversation_id:
                        self.last_conversation_id = delta_b.conversation_id
                    yield delta_b
                    if delta_b.kind == "finish":
                        self._last_success = time.time()
                        self._consecutive_failures = 0
                    continue

                delta = im.decode(frame)
                if delta.kind == "error":
                    err = self._raise_for(200, delta.error_message, code=delta.error_code)
                    self.last_error = err
                    raise err
                if delta.conversation_id:
                    self.last_conversation_id = delta.conversation_id
                yield delta
                if delta.kind == "finish":
                    self._last_success = time.time()
                    self._consecutive_failures = 0
        finally:
            resp.close()

    def chat(self, text: str, **kw: Any) -> ChatResult:
        out = ChatResult()
        texts: list[str] = []
        thinks: list[str] = []
        for delta in self.chat_stream(text, **kw):
            if delta.text:
                texts.append(delta.text)
            if delta.conversation_id:
                out.conversation_id = delta.conversation_id
            out.suggestions.extend(delta.suggestions)
        out.text = "".join(texts)
        out.thinking = "".join(thinks)
        if not out.conversation_id:
            out.conversation_id = self.last_conversation_id
        return out

    # ------------------------------------------------------------------ #
    # image / video generation (web samantha endpoints)
    # ------------------------------------------------------------------ #
    def _post_events(self, path: str, body: dict[str, Any],
                     timeout: float = 180.0) -> tuple[str, list[dict[str, Any]]]:
        """POST a JSON body, read the SSE stream, return (raw_text, frames)."""
        raw = json.dumps(body, ensure_ascii=False)
        self._total += 1
        self._throttle()
        self.bootstrap()
        try:
            url, headers = self._signed(path, raw)
        except SignerUnavailable as e:
            raise SignerBroken("cannot sign the request: %s" % e) from e
        headers.update({"Content-Type": "application/json; encoding=utf-8",
                        "Agw-Js-Conv": "str"})
        resp = self.http.post(url, data=raw.encode("utf-8"), headers=headers,
                              timeout=timeout, stream=True)
        ctype = resp.headers.get("content-type") or ""
        if "event-stream" not in ctype:
            detail = (resp.text or "")[:800]
            resp.close()
            raise self._raise_for(resp.status_code, detail)
        chunks: list[bytes] = []
        try:
            for chunk in resp.iter_content(chunk_size=None):
                if chunk:
                    chunks.append(chunk)
        finally:
            resp.close()
        text = b"".join(chunks).decode("utf-8", "replace")
        return text, media.events_from_text(text)

    def _media_error(self, blocker: tuple[str, int, str]) -> DoubaoError:
        kind, code, msg = blocker
        if kind == "not_logged_in":
            return NotLoggedIn(msg or "session expired", code=code)
        if kind == "risk_control":
            hint = self._risk_control_hint() if code == 710022002 else self._captcha_hint()
            return RiskControl(msg or "risk control", code=code, hint=hint)
        if kind == "quota":
            return DoubaoError(msg or "quota exhausted", kind="quota",
                               hint="daily quota exhausted; wait for it to reset or use another account")
        return DoubaoError(msg or "upstream error", code=code, kind="upstream")

    def generate_image(self, prompt: str, *, model: str = "", ratio: str = "1:1",
                       style: str = "", timeout: float = 180.0) -> list[str]:
        """Generate images; returns a list of image URLs."""
        body = media.build_image_body(prompt, model=model or media.DEFAULT_IMAGE_MODEL,
                                      ratio=ratio, style=style)
        text, frames = self._post_events(media.IMAGE_PATH, body, timeout=timeout)
        blocker = media.find_blocker(text, frames)
        if blocker:
            raise self._media_error(blocker)
        urls = media.extract_image_urls(frames)
        if not urls:
            said = media.collect_text(frames)
            raise DoubaoError("image generation returned no image: %s" % (said[:300] or "empty"),
                              kind="upstream")
        self._last_success = time.time()
        return urls

    def _latest_messages(self, conversation_id: str, batch_size: int = 30) -> list[dict[str, Any]]:
        """POST /alice/conversation/latest_messagelist (web query, unsigned)."""
        q = media.messagelist_query(self.session)
        headers = {
            "Content-Type": "application/json",
            "Accept": "*/*",
            "Referer": params.BASE_URL + "/chat/" + conversation_id,
            "Origin": params.BASE_URL,
            "Agw-Js-Conv": "str, str",
        }
        r = self.http.post(params.BASE_URL + "/alice/conversation/latest_messagelist",
                           params=q,
                           json={"request_list": [{"conversation_id": conversation_id,
                                                   "batch_size": batch_size}]},
                           headers=headers, timeout=60)
        try:
            data = r.json()
        except Exception as e:
            raise DoubaoError("latest_messagelist returned non-json (HTTP %s): %s"
                              % (r.status_code, (r.text or "")[:200])) from e
        code = data.get("code")
        if code:
            msg = str(data.get("msg") or "")
            if str(code) in ("710012000", "710012001", "1000001") or "登录已过期" in msg:
                raise NotLoggedIn("latest_messagelist: %s (code %s)" % (msg or "not logged in", code),
                                  code=int(code) if str(code).isdigit() else 0)
            raise DoubaoError("latest_messagelist error: %s" % msg,
                              kind="upstream", code=int(code) if str(code).isdigit() else 0)
        return (((data.get("data") or {}).get("message_map") or {}).get(conversation_id)) or []

    def _archive_conversation(self, conversation_id: str, local_conversation_id: str = "",
                              bot_id: str | None = None) -> bool:
        """POST /alice/conversation/archive -> hide the conversation from the sidebar.

        The web UI has a "删除对话" shortcut, but the main JS bundle exposes no
        delete endpoint - archive is what the frontend does expose. Best effort:
        returns False on any failure, never raises.
        """
        if not conversation_id:
            return False
        q = media.messagelist_query(self.session)
        headers = {
            "Content-Type": "application/json",
            "Accept": "*/*",
            "Referer": params.BASE_URL + "/chat/" + conversation_id,
            "Origin": params.BASE_URL,
            "Agw-Js-Conv": "str, str",
        }
        body = {"conversation_id": conversation_id,
                "bot_id": bot_id or im.DEFAULT_BOT_ID,
                "local_conversation_id": local_conversation_id}
        try:
            r = self.http.post(params.BASE_URL + media.ARCHIVE_PATH, params=q,
                               json=body, headers=headers, timeout=60)
            data = r.json()
        except Exception:
            return False
        return not data.get("code")

    def generate_video(self, prompt: str, *, model: str = "", duration: int = 10,
                       ratio: str = "16:9", timeout: float = 600.0,
                       poll_interval: float = 6.0, archive: bool = True) -> dict[str, Any]:
        """Generate a video; blocks until a URL is available (or timeout).

        The web build answers the submission with "正在生成…" and no task url; the
        finished video arrives later as a NEW message in the conversation
        (block_type 2074, creations[].video.download_url). So we poll
        /alice/conversation/latest_messagelist for that message.

        Upstream treats video generation as a chat ability and creates a new
        conversation for each submission (we send conversation_id=""). When
        ``archive`` is true (default) that conversation is archived right after
        the video URL is obtained, so the sidebar stays clean.
        """
        body = media.build_video_body(prompt, model=model or media.DEFAULT_VIDEO_MODEL,
                                      duration=duration, ratio=ratio)
        text, frames = self._post_events(media.VIDEO_PATH, body, timeout=180.0)
        blocker = media.find_blocker(text, frames)
        if blocker:
            raise self._media_error(blocker)

        ack = media.extract_ack_meta(text, frames)
        cid = (ack.get("conversation_id")
               or media.extract_conversation_id(text, frames)
               or media.conversation_id(frames) or self.last_conversation_id)
        local_cid = (ack.get("local_conversation_id")
                     or body.get("client_meta", {}).get("local_conversation_id", ""))
        archived: bool | None = None

        def result(video: dict[str, Any], msg: str = "") -> dict[str, Any]:
            nonlocal archived
            if archive and cid and archived is None:
                archived = self._archive_conversation(cid, local_cid)
            self._last_success = time.time()
            out = {"url": video.get("url", ""),
                   "cover_url": video.get("cover_url") or video.get("cover", ""),
                   "task_id": video.get("task_id", ""),
                   "conversation_id": cid, "message": msg}
            if archive:
                out["archived"] = bool(archived)
            return out

        # old event_type protocol: the url may already be in the submit stream
        videos = media.extract_video_urls(frames)
        if videos:
            return result(videos[0], media.collect_text(frames))

        if not cid:
            raise DoubaoError("video task was not accepted: no conversation id",
                              kind="upstream")

        deadline = time.time() + timeout
        last_text = ""
        confirmed = False
        while time.time() < deadline:
            # Do not swallow errors here: an expired session must surface as
            # NotLoggedIn at once, not keep the poll loop silent for 10 minutes.
            msgs = self._latest_messages(cid)
            video = media.video_from_messages(msgs)
            if video and video.get("url"):
                return result(video, last_text)
            if not confirmed and media.needs_confirmation(media.latest_message_text(msgs)):
                # The ability answered with a "视频方案…是否按以上参数开始生成视频？"
                # question instead of starting: the task is NOT submitted until we
                # reply in the same conversation. Do it for the caller.
                confirmed = True
                for _ in self.chat_stream("确认，按以上参数开始生成", conversation_id=cid):
                    pass
                continue
            time.sleep(poll_interval)

        raise DoubaoError("video task in conversation %s timed out waiting for a url"
                          % cid, kind="timeout",
                          hint="doubao is still generating; check the web UI later")

    # ------------------------------------------------------------------ #
    # legacy endpoint (kept for comparison; no multi-turn, no reasoning)
    # ------------------------------------------------------------------ #
    def _legacy_stream(self, text: str, *, need_deep_think: int = 0,
                       images: Iterable[dict[str, Any]] = (),
                       files: Iterable[dict[str, Any]] = (),
                       conversation_id: str = "", bot_id: str = "") -> Iterator[im.Delta]:
        body = protocol.chat_body(text, need_deep_think=need_deep_think, images=images,
                                  files=files, conversation_id=conversation_id, bot_id=bot_id)
        raw = json.dumps(body, ensure_ascii=False)
        self._total += 1
        self._throttle()
        self.bootstrap()
        try:
            url, headers = self._signed(params.CHAT_PATH, raw)
        except SignerUnavailable as e:
            raise SignerBroken("cannot sign the request: %s" % e) from e

        resp = self.http.post(url, data=raw.encode("utf-8"), headers=headers,
                              timeout=self.timeout, stream=True)
        if "event-stream" not in (resp.headers.get("content-type") or ""):
            detail = (resp.text or "")[:800]
            resp.close()
            raise self._raise_for(resp.status_code, detail)
        try:
            for frame in protocol.iter_sse_frames(_iter_lines_utf8(resp)):
                ev = protocol.decode_event(frame)
                if ev.error_code:
                    err = self._raise_for(200, ev.error_message or "", code=ev.error_code)
                    self.last_error = err
                    raise err
                yield im.Delta(kind="text" if ev.text else "other", text=ev.text,
                               conversation_id=ev.conversation_id, raw=frame)
                if ev.is_final:
                    self._last_success = time.time()
                    return
        finally:
            resp.close()

    # ------------------------------------------------------------------ #
    # error mapping
    # ------------------------------------------------------------------ #
    def _captcha_hint(self) -> str:
        """710022004: measured to coincide with an EXPIRED session as well.

        2026-12-17: with a web session whose /passport/account/info/v2/ answered
        "会话过期", /chat/completion returned 710022002 (and, with other query
        shapes, 710022004 / 710012001). After a fresh browser login the very same
        request succeeded. So check the session first; only if it is known-good
        treat this as an upstream throttle.
        """
        return ("Upstream answered 710022004. Check the session first: an expired "
                "cookie jar has produced this code as well (verify with "
                "`python -m doubao_client doctor --live`, or re-login in a browser). "
                "If the session is fresh, back off and lower the request rate.")

    def _risk_control_hint(self) -> str:
        """710022002: upstream says 当前服务访问频繁; an expired session also shows it.

        Measured 2026-12-17: a jar whose session had expired answered 710022002
        for /chat/completion; after a fresh browser login the same request
        returned content. So the first thing to rule out is the session, not the
        signer and not a throttle.
        """
        return ("Upstream says 当前服务访问频繁 (710022002). Measured: this is also "
                "what an EXPIRED web session gets — check with "
                "`python -m doubao_client doctor --live`, re-export cookies from a "
                "fresh browser login if expired. If the session is fresh, it is an "
                "upstream throttle: wait and slow down (DOUBAO_MIN_INTERVAL).")

    def _raise_for(self, status: int, text: str, code: int = 0) -> DoubaoError:
        if not code:
            try:
                data = json.loads(text)
                if isinstance(data, dict):
                    code = int(data.get("code") or data.get("error_code") or 0)
            except Exception:
                pass

        # An expired session can masquerade as risk control depending on the query
        # parameters. The body always names the real cause, so trust it over the code.
        if code in EXPIRY_MASQUERADE_CODES and any(m in text for m in EXPIRY_MARKERS):
            return NotLoggedIn(
                "upstream says the session expired (code %s, body says 登录已过期)" % code,
                code=code, upstream={"status": status, "body": text})

        if status == 401 or code in NOT_LOGGED_IN_CODES:
            return NotLoggedIn("upstream says the session is not logged in (code %s)" % (code or status),
                               code=code, upstream={"status": status, "body": text})
        if code in RISK_CONTROL_CODES:
            return RiskControl(
                "upstream rejected the request with risk control (code %s)" % code,
                code=code,
                hint=self._captcha_hint() if code in CAPTCHA_CODES
                else self._risk_control_hint(),
                upstream={"status": status, "body": text})
        if code in BAD_REQUEST_CODES:
            return DoubaoError(
                "upstream rejected the request body (code %s): %s" % (code, text[:200]),
                code=code, kind="bad_request",
                hint="the uplink shape is wrong; see docs/CLIENT_PROTOCOL.md §0 "
                     "(content_block[].content.text_block.text)",
                upstream={"status": status, "body": text})
        return DoubaoError("upstream error (HTTP %s, code %s): %s" % (status, code, text[:400]),
                           code=code, upstream={"status": status, "body": text})

    # ------------------------------------------------------------------ #
    # diagnostics
    # ------------------------------------------------------------------ #
    def diagnose(self, live: bool = False) -> dict[str, Any]:
        """Walk every dependency and say which one is broken, in plain words."""
        from .signer import SIDECAR, Signer

        report: dict[str, Any] = {"checks": [], "ok": True}

        def add(name: str, ok: bool, detail: str, fix: str = "") -> None:
            report["checks"].append({"check": name, "ok": ok, "detail": detail, "fix": fix})
            if not ok:
                report["ok"] = False

        add("session", True, "device_id=%s cookies=%d sessionid=%s"
            % (self.session.device_id, len(self.session.cookies),
               "yes" if self.session.has_login() else "no"),
            "" if self.session.has_login() else
            "run `python -m doubao_client serve` and open /login, or import cookies")

        vendor = SIDECAR.parent / "vendor" / "webmssdk.js"
        if vendor.exists():
            import hashlib

            digest = hashlib.sha256(vendor.read_bytes()).hexdigest()
            add("sdk", True, "%s (%d bytes, sha256 %s…)"
                % (vendor.name, vendor.stat().st_size, digest[:16]))
        else:
            add("sdk", False, "missing: %s" % vendor,
                "python tools/fetch_sdk.py --version <ver>")

        if vendor.exists():
            signer = Signer()
            try:
                signer.start()
                sig = signer.sign("/chat/completion?aid=%s" % params.AID,
                                  body="{}", method="POST",
                                  ttwid=self.session.cookies.get("ttwid", ""))
                got = [k for k in sig.headers if k.lower() == "x-bogus"]
                add("signing", bool(got), "X-Bogus %s" % (sig.headers.get("X-Bogus", "")[:16] or "MISSING"),
                    "" if got else "SDK present but not signing: rebuild it")
            except Exception as e:
                add("signing", False, str(e)[:200],
                    "check `node signer/selftest.js`; node >= 18 and jsdom installed?")
            finally:
                signer.stop()

        if live:
            if not self.session.has_login() and not self.session.cookies.get("ttwid"):
                add("live", False, "skipped: no identity yet", "log in first")
            else:
                try:
                    r = self.chat("ping", need_deep_think=0)
                    add("live", True, "replied %d chars (conversation %s)"
                        % (len(r.text), r.conversation_id or "-"))
                except DoubaoError as e:
                    add("live", False, "%s: %s" % (e.kind, str(e)[:150]), e.hint)

        return report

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
            info.update({"alive": True, "sample": result.text[:80],
                         "conversation_id": result.conversation_id})
        except DoubaoError as e:
            info.update({"alive": False, "error_kind": e.kind, "error": str(e)[:300]})
        return info
