"""OpenAI-compatible HTTP surface (stdlib only: no FastAPI, no browser).

Endpoints
    GET  /health
    GET  /auth/status
    GET  /v1/models
    POST /v1/chat/completions        (stream + non-stream)
    POST /v1/images/generations      (OpenAI images API)
    POST /v1/videos/generations      (blocks until the video URL is ready)

Auth: set DOUBAO_API_KEY to require `Authorization: Bearer <key>`.
`DOUBAO_API_KEY=any` accepts any non-empty token.
"""

from __future__ import annotations

import json
import os
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Iterator
from urllib.parse import unquote as urllib_parse_unquote

from . import im_protocol as im
from .client import DoubaoClient, DoubaoError, NotLoggedIn, RiskControl
from .session import Session

MODELS = {
    "doubao": {"need_deep_think": 0, "label": "quick"},
    "doubao-pro": {"need_deep_think": 0, "label": "quick (alias)"},
    "doubao-think": {"need_deep_think": 1, "label": "think (reasoning trace)"},
    "doubao-expert": {"need_deep_think": 3, "label": "expert (deep reasoning)"},
}

# Media models. Kept apart from MODELS so /v1/chat/completions does not accept them.
IMAGE_MODELS = {
    "Seedream 5.0": {"kind": "image", "ratios": ["1:1", "16:9", "9:16", "4:3", "3:4"],
                     "label": "豆包生图旗舰档"},
    "Seedream 5.0 Lite": {"kind": "image", "ratios": ["1:1", "16:9", "9:16", "4:3", "3:4"],
                          "label": "生图 Lite"},
    "Seedream 4.5": {"kind": "image", "ratios": ["1:1", "16:9", "9:16", "4:3", "3:4"],
                     "label": "默认生图档"},
    "Seedream 4.0": {"kind": "image", "ratios": ["1:1", "16:9", "9:16", "4:3", "3:4"],
                     "label": "生图 4.0"},
}
VIDEO_MODELS = {
    "Seedance 2.5": {"kind": "video", "durations": [5, 10],
                     "ratios": ["16:9", "9:16", "1:1"], "label": "视频高画质档"},
    "Seedance 2.0": {"kind": "video", "durations": [5, 10],
                     "ratios": ["16:9", "9:16", "1:1"], "label": "默认视频档"},
    "Seedance 2.0 Mini": {"kind": "video", "durations": [5, 10],
                          "ratios": ["16:9", "9:16", "1:1"], "label": "视频快速档"},
}


def _ratio_from_size(size: str) -> str:
    """Map an OpenAI `size` (e.g. 1024x1024 / 1792x1024) onto a ratio string."""
    s = (size or "").strip().lower().replace(" ", "")
    known = {"1024x1024": "1:1", "1792x1024": "16:9", "1024x1792": "9:16",
             "1152x864": "4:3", "864x1152": "3:4", "1280x720": "16:9",
             "720x1280": "9:16", "1024x1536": "3:4", "1536x1024": "4:3"}
    if s in known:
        return known[s]
    if "x" in s:
        try:
            w, h = s.split("x", 1)
            w, h = int(w), int(h)
            from math import gcd

            g = gcd(w, h)
            return "%d:%d" % (w // g, h // g)
        except Exception:
            return ""
    return s if ":" in s else ""

API_KEY = os.environ.get("DOUBAO_API_KEY", "")
STATE: dict[str, Any] = {"client": None, "started": time.time(), "requests": 0, "lock": threading.Lock()}

# Conversation memory. The upstream does NOT remember turns for us (verified:
# a continuation carrying only conversation_id answers as if new), so the server
# keeps the transcript per conversation_id and replays it on each request.
# Backed by a file so a container restart does not silently lose conversations.
from .transcripts import STORE as TRANSCRIPTS  # noqa: E402

remember = TRANSCRIPTS.append
history_for = TRANSCRIPTS.history

# QR login park: one in-flight ticket at a time, refreshed on expiry.
QR_STATE: dict[str, Any] = {"login": None, "ticket": "", "png": b"", "expires": 0.0,
                            "lock": threading.Lock()}

# Remembers the phone number between /login/start and /login/code, so the browser
# does not have to send it twice.
MobileState: dict[str, str] = {"mobile": "", "country": ""}

# Phone+SMS login (slider solved by the human, in their own browser).
LOGIN_STATE: dict[str, Any] = {"flow": None, "lock": threading.Lock()}


def get_login_flow() -> Any:
    from .login_flow import LoginFlow

    with LOGIN_STATE["lock"]:
        flow = LOGIN_STATE.get("flow")
        if flow is None:
            flow = LoginFlow(get_client().session)
            LOGIN_STATE["flow"] = flow
        return flow


def _new_qr_login(session: Session | None = None) -> Any:
    from .auth import QRLogin

    return QRLogin(session)


# The login page lives in doubao_client/login_page.py so it can be edited
# without touching this file.
from .login_page import LOGIN_PAGE  # noqa: E402


def get_client() -> DoubaoClient:
    with STATE["lock"]:
        cli = STATE.get("client")
        if cli is None:
            cli = DoubaoClient(Session.load())
            STATE["client"] = cli
        return cli


# --------------------------------------------------------------------------- #
# OpenAI <-> doubao translation
# --------------------------------------------------------------------------- #

def _part_text(part: Any) -> tuple[str, list[str]]:
    if isinstance(part, str):
        return part, []
    if not isinstance(part, dict):
        return "", []
    kind = part.get("type")
    if kind in ("text", "input_text"):
        return str(part.get("text") or ""), []
    if kind == "image_url":
        url = part.get("image_url")
        if isinstance(url, dict):
            url = url.get("url")
        return "", [str(url)] if url else []
    return "", []


def flatten_messages(messages: list[dict[str, Any]]) -> tuple[str, list[str]]:
    """Collapse an OpenAI message list into one prompt + image URLs.

    The doubao endpoint consumes content blocks, not a role-tagged history, so
    multi-turn context is folded into the prompt unless the caller passes a
    ``conversation_id`` (upstream then owns the history).
    """
    system: list[str] = []
    turns: list[str] = []
    images: list[str] = []
    for msg in messages or []:
        role = str(msg.get("role") or "user")
        content = msg.get("content")
        texts: list[str] = []
        if isinstance(content, list):
            for part in content:
                t, imgs = _part_text(part)
                if t:
                    texts.append(t)
                images.extend(imgs)
        elif isinstance(content, str):
            texts.append(content)
        joined = "\n".join(x for x in texts if x).strip()
        if not joined:
            continue
        if role == "system":
            system.append(joined)
        elif role == "assistant":
            turns.append("assistant: %s" % joined)
        else:
            turns.append(joined if not turns else "user: %s" % joined)
    return "\n\n".join(system + turns).strip(), images


def _sse(payload: dict[str, Any]) -> bytes:
    return ("data: " + json.dumps(payload, ensure_ascii=False) + "\n\n").encode("utf-8")


# --------------------------------------------------------------------------- #
# HTTP layer
# --------------------------------------------------------------------------- #

class Handler(BaseHTTPRequestHandler):
    server_version = "doubao2api-client/0.1"
    protocol_version = "HTTP/1.1"

    # -- helpers --------------------------------------------------------- #
    def _json(self, status: int, payload: dict[str, Any]) -> None:
        blob = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(blob)))
        self.end_headers()
        self.wfile.write(blob)

    def _authorized(self) -> bool:
        if not API_KEY:
            return True
        header = self.headers.get("authorization", "")
        token = header[7:].strip() if header.lower().startswith("bearer ") else ""
        if API_KEY == "any":
            return bool(token)
        return token == API_KEY

    def _require_auth(self) -> bool:
        if self._authorized():
            return True
        self._json(401, {"error": {"message": "invalid api key", "type": "auth"}})
        return False

    def log_message(self, fmt: str, *args: Any) -> None:  # quieter, query-free logging
        # Query strings are deliberately dropped: /login/status carries a ticket
        # and other routes can carry user content. Path + status code is enough.
        path = (getattr(self, "path", "") or "").split("?")[0]
        code = args[1] if len(args) > 1 else "-"
        print("[%s] %s %s %s" % (self.log_date_time_string(),
                                 getattr(self, "command", "-"), path, code))

    # -- routes ---------------------------------------------------------- #
    def _authed_or_loopback(self) -> bool:
        """Login endpoints: open on loopback, or with `?key=<api key>` from afar.

        A browser cannot send a bearer header on a plain navigation, so when the
        service runs in a container (browser is not on the same host) the login
        page must be reachable another way. `?key=` carries the same secret in
        the URL; it is only accepted when DOUBAO_API_KEY is actually set.
        """
        if self._authorized():
            return True
        host = (self.client_address or ("",))[0]
        if host in ("127.0.0.1", "::1", "localhost"):
            return True
        if API_KEY and "?" in self.path:
            query = self.path.split("?", 1)[1]
            for part in query.split("&"):
                if part.startswith("key="):
                    from urllib.parse import unquote

                    given = unquote(part[4:])
                    return given == API_KEY or API_KEY == "any" and bool(given)
        return False

    def _qr_image(self) -> None:
        from .auth import AuthError

        with QR_STATE["lock"]:
            login = QR_STATE.get("login")
            fresh = (QR_STATE.get("png") and time.time() < QR_STATE.get("expires", 0) - 3)
            if login is None or not fresh:
                login = _new_qr_login(get_client().session)
                try:
                    qr = login.create()
                except Exception as e:
                    return self._json(502, {"error": {"message": "qr create failed: %s" % e,
                                                      "type": "login_error"}})
                QR_STATE.update({"login": login, "ticket": qr["ticket"], "png": qr["qr_png"],
                                 "expires": time.time() + float(qr.get("expires_in") or 60)})
            png = QR_STATE["png"]
        self.send_response(200)
        self.send_header("Content-Type", "image/png")
        self.send_header("Content-Length", str(len(png)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(png)

    def _qr_status(self, query: str) -> None:
        from .auth import AuthError

        q = {}
        for part in (query or "").split("&"):
            if "=" in part:
                k, v = part.split("=", 1)
                q[k] = urllib_parse_unquote(v)
        ticket = q.get("ticket") or ""

        with QR_STATE["lock"]:
            login = QR_STATE.get("login")
            current = QR_STATE.get("ticket") or ""
            if ticket and current and ticket != current:
                return self._json(200, {"status": "expired", "message": "二维码已刷新",
                                        "reload": True, "ticket": current})
            if login is None:
                return self._json(200, {"status": "expired", "message": "还没有二维码，正在获取",
                                        "reload": True, "ticket": ""})
            try:
                res = login.poll(current)
            except AuthError as e:
                return self._json(200, {"status": "failed", "message": str(e)[:300],
                                        "ticket": current, "reload": True})
            status = res.get("status", "pending")
            cookies = res.get("cookies") or {}
            if status == "confirmed" and cookies:
                client = get_client()
                client.session.cookies.update(cookies)
                try:
                    client.session.save()
                except Exception:
                    pass
                http = getattr(client, "http", None)
                if http is not None:
                    http.cookies.update(cookies)
                STATE["client"] = client
                QR_STATE.update({"login": None, "ticket": "", "png": b"", "expires": 0.0})
            elif status == "expired":
                QR_STATE.update({"login": None, "ticket": "", "png": b"", "expires": 0.0})
        out = {"status": status, "message": res.get("message", ""), "ticket": current,
               "has_session": bool((res.get("cookies") or {}).get("sessionid"))}
        if status == "expired":
            out["reload"] = True
        self._json(200, out)

    def do_GET(self) -> None:  # noqa: N802
        path = self.path.split("?")[0].rstrip("/") or "/"
        query = self.path.split("?", 1)[1] if "?" in self.path else ""
        if path in ("/login", "/login/qr", "/login/status", "/login/browser",
                    "/login/browser/url", "/login/pair/status"):
            if not self._authed_or_loopback():
                return self._json(401, {"error": {"message": "invalid api key", "type": "auth"}})
            if path == "/login":
                import json as _json

                from .countries import compact

                # the country table is injected so the page can offer the same
                # searchable selector the desktop client has
                html = (LOGIN_PAGE
                        .replace("__COUNTRIES__",
                                 _json.dumps(compact(), ensure_ascii=False))
                        .replace("__T__", str(int(time.time())))).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(html)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                return self.wfile.write(html)
            if path == "/login/browser":
                from .login_browser_page import LOGIN_BROWSER_PAGE
                from .pairing import STORE

                params = dict(p.split("=", 1) for p in query.split("&") if "=" in p) \
                    if query else {}
                ttl = float(params.get("ttl", 0) or 0) or None

                # A token in the query means the caller already issued a ticket (the
                # CLI does this). Reuse it instead of minting a second one, otherwise
                # the page carries a token the waiting process never sees.
                existing = params.get("token", "").strip()
                ticket = STORE.get(existing) if existing else None
                if ticket is None:
                    ticket = STORE.issue(note=params.get("note", ""), ttl=ttl)

                base = (os.environ.get("DOUBAO_PUBLIC_URL")
                        or "http://%s" % (self.headers.get("host") or
                                          "%s:%d" % self.server.server_address[:2]))
                html = (LOGIN_BROWSER_PAGE
                        .replace("__TOKEN__", ticket.token)
                        .replace("__EXPIRES__", str(int(ticket.ttl)))
                        .replace("__OFFLINE__", "false")
                        ).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(html)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                return self.wfile.write(html)
            if path == "/login/browser/url":
                from .pairing import STORE

                params = dict(p.split("=", 1) for p in query.split("&") if "=" in p) \
                    if query else {}
                ttl = float(params.get("ttl", 0) or 0) or None
                ticket = STORE.issue(note=params.get("note", ""), ttl=ttl)
                base = (os.environ.get("DOUBAO_PUBLIC_URL")
                        or "http://%s" % (self.headers.get("host") or
                                          "%s:%d" % self.server.server_address[:2]))
                return self._json(200, {
                    "ok": True,
                    "ticket": ticket.as_public(),
                    "url": "%s/login/browser?token=%s"
                           % (base.rstrip("/"), ticket.token),
                })
            if path == "/login/pair/status":
                from .pairing import STORE

                params = dict(p.split("=", 1) for p in query.split("&") if "=" in p) \
                    if query else {}
                token = params.get("token", "")
                if not token:
                    return self._json(400, {"ok": False, "message": "token required"})
                ticket = STORE.get(token)
                if ticket is None:
                    return self._json(404, {"ok": False, "message": "unknown token"})
                return self._json(200, {"ok": True, **ticket.as_public()})
            if path == "/login/qr":
                return self._qr_image()
            return self._qr_status(query)

        if path == "/health":
            cli = get_client()
            return self._json(200, {
                "status": "ok",
                "logged_in": cli.session.has_login(),
                "sign_mode": cli.sign_mode,
                "device_id": cli.session.device_id,
                "uptime_s": round(time.time() - STATE["started"], 1),
                "requests": STATE["requests"],
                "conversations": TRANSCRIPTS.stats(),
            })
        if not self._require_auth():
            return
        if path == "/v1/models":
            data = [
                {"id": mid, "object": "model", "created": 0, "owned_by": "doubao",
                 "description": meta["label"]} for mid, meta in MODELS.items()
            ]
            for mid, meta in IMAGE_MODELS.items():
                data.append({"id": mid, "object": "model", "created": 0,
                             "owned_by": "doubao", "description": meta["label"],
                             "kind": "image", "ratios": meta["ratios"]})
            for mid, meta in VIDEO_MODELS.items():
                data.append({"id": mid, "object": "model", "created": 0,
                             "owned_by": "doubao", "description": meta["label"],
                             "kind": "video", "durations": meta["durations"],
                             "ratios": meta["ratios"]})
            return self._json(200, {"object": "list", "data": data})
        if path == "/auth/status":
            return self._json(200, get_client().health())
        self._json(404, {"error": {"message": "not found: %s" % path, "type": "not_found"}})

    def do_POST(self) -> None:  # noqa: N802
        path = self.path.split("?")[0].rstrip("/") or "/"
        if path == "/login/collect":
            # Reached from the USER's browser, possibly on another machine, so it is
            # not loopback-only. The one-shot ticket IS the credential; the payload is
            # only accepted for a ticket this server issued.
            return self._login_collect()
        if path.startswith("/login/"):
            if not self._authed_or_loopback():
                return self._json(401, {"error": {"message": "invalid api key", "type": "auth"}})
            return self._login_post(path)
        if not self._require_auth():
            return
        CHAT = "/v1/chat/completions"
        IMAGES = "/v1/images/generations"
        VIDEOS = "/v1/videos/generations"
        if path not in (CHAT, IMAGES, VIDEOS):
            return self._json(404, {"error": {"message": "not found: %s" % path, "type": "not_found"}})
        try:
            length = int(self.headers.get("content-length") or 0)
            body = json.loads(self.rfile.read(length) or b"{}")
        except Exception as e:
            return self._json(400, {"error": {"message": "bad json: %s" % e, "type": "bad_request"}})
        if path == CHAT:
            return self._chat(body)
        if path == IMAGES:
            return self._images(body)
        return self._videos(body)

    # -- image generation (OpenAI /v1/images/generations) ------------------- #
    def _images(self, body: dict[str, Any]) -> None:
        prompt = str(body.get("prompt") or "").strip()
        if not prompt:
            return self._json(400, {"error": {"message": "prompt is required",
                                              "type": "invalid_request_error"}})
        model = str(body.get("model") or "Seedream 4.5")
        if model not in IMAGE_MODELS:
            return self._json(400, {"error": {"message": "unknown image model %r" % model,
                                              "type": "invalid_request_error"}})
        ratio = (str(body.get("ratio") or body.get("aspect_ratio") or "")
                 or _ratio_from_size(str(body.get("size") or "")) or "1:1")
        style = str(body.get("style") or "")
        n = body.get("n") or 1
        try:
            n = max(1, min(int(n), 4))
        except Exception:
            n = 1
        refs = body.get("image") or body.get("images") or body.get("reference_images")
        if refs:
            return self._json(400, {"error": {
                "message": "reference images are not wired yet (upload flow pending)",
                "type": "not_implemented"}})

        cli = get_client()
        STATE["requests"] += 1
        urls: list[str] = []
        try:
            for _ in range(n):
                urls.extend(cli.generate_image(prompt, model=model, ratio=ratio, style=style))
        except DoubaoError as e:
            status = 503 if isinstance(e, (NotLoggedIn, RiskControl)) else 502
            return self._json(status, {"error": e.as_dict()})

        data = []
        fmt = str(body.get("response_format") or "url")
        for u in urls:
            if fmt == "b64_json":
                try:
                    import base64

                    r = cli.http.get(u, timeout=120)
                    data.append({"b64_json": base64.b64encode(r.content).decode("ascii")})
                    continue
                except Exception:
                    pass
            data.append({"url": u})
        return self._json(200, {"created": int(time.time()), "data": data,
                                "images": urls, "model": model})

    # -- video generation (blocking) --------------------------------------- #
    def _videos(self, body: dict[str, Any]) -> None:
        prompt = str(body.get("prompt") or "").strip()
        if not prompt:
            return self._json(400, {"error": {"message": "prompt is required",
                                              "type": "invalid_request_error"}})
        model = str(body.get("model") or "Seedance 2.0 Mini")
        if model not in VIDEO_MODELS:
            return self._json(400, {"error": {"message": "unknown video model %r" % model,
                                              "type": "invalid_request_error"}})
        try:
            duration = int(body.get("duration") or body.get("seconds") or 10)
        except Exception:
            duration = 10
        duration = max(4, min(15, duration))
        ratio = str(body.get("ratio") or body.get("aspect_ratio") or "16:9")
        if ratio.lower() == "auto" or ratio == "自动":
            ratio = ""

        cli = get_client()
        STATE["requests"] += 1
        try:
            res = cli.generate_video(prompt, model=model, duration=duration, ratio=ratio)
        except DoubaoError as e:
            status = 503 if isinstance(e, (NotLoggedIn, RiskControl)) else 502
            if e.kind == "timeout":
                status = 504
            return self._json(status, {"error": e.as_dict()})

        url = res.get("url", "")
        return self._json(200, {
            "created": int(time.time()), "model": model, "status": "completed",
            "data": ([{"url": url, "cover_url": res.get("cover_url", "")}] if url else []),
            "videos": [{"video_url": url, "cover_url": res.get("cover_url", "")}],
            "conversation_id": res.get("conversation_id", ""),
            "message": res.get("message", ""),
            "archived": res.get("archived"),
        })

    # -- browser-paired login ---------------------------------------------- #
    def _login_collect(self) -> None:
        """Receive a cookie jar from the user's browser, gated by a one-shot ticket."""
        from .pairing import STORE

        try:
            length = int(self.headers.get("content-length") or 0)
            body = json.loads(self.rfile.read(length) or b"{}")
        except Exception as e:
            return self._json(400, {"ok": False, "message": "bad json: %s" % e})

        token = str(body.get("token") or "").strip()
        raw_cookies = body.get("cookies")
        device_id = str(body.get("device_id") or "").strip()

        if isinstance(raw_cookies, str):
            from .browser_login import parse_cookie_header

            cookies = parse_cookie_header(raw_cookies)
        elif isinstance(raw_cookies, dict):
            cookies = {str(k): str(v) for k, v in raw_cookies.items()}
        else:
            cookies = {}

        if not token:
            return self._json(400, {"ok": False, "message": "token required"})
        if not cookies:
            return self._json(400, {"ok": False, "message": "no cookies supplied"})

        ok, reason = STORE.consume(token, cookies, device_id)
        if not ok:
            return self._json(400, {"ok": False, "message": reason})

        # adopt it on the live client, exactly like the manual import path
        client = get_client()
        client.session.cookies.update(cookies)
        if device_id:
            client.session.device_id = device_id
        elif cookies.get("passport_web_did"):
            client.session.device_id = cookies["passport_web_did"]
        try:
            client.session.save()
        except Exception:
            pass
        http = getattr(client, "http", None)
        if http is not None:
            http.cookies.update(cookies)
        STATE["client"] = client

        LOGIN_STATE["flow"] = None
        return self._json(200, {
            "ok": True,
            "cookies": len(cookies),
            "logged_in": client.session.has_login(),
        })

    # -- phone + SMS login (slider is solved in the user's browser) --------- #
    def _login_post(self, path: str) -> None:
        """Phone + SMS login over the routes the desktop client really uses.

        Verified live (reference/PROTOCOL.md §0):
            POST /passport/web/send_code/   {mobile, type: 7}
            POST /passport/web/sms_login/   {mobile, code, type: 7}
        """
        from .sms_login import LoginError, SmsLogin

        try:
            length = int(self.headers.get("content-length") or 0)
            body = json.loads(self.rfile.read(length) or b"{}")
        except Exception as e:
            return self._json(400, {"ok": False, "message": "bad json: %s" % e})

        client = get_client()
        flow = SmsLogin(client.session)

        try:
            if path == "/login/start":
                mobile = str(body.get("mobile") or "").strip()
                country = str(body.get("country_code") or "").strip()
                out = flow.start(mobile,
                                 existing_account=not bool(body.get("new_account")),
                                 country_code=country)
                MobileState["mobile"] = flow.mobile or mobile
                MobileState["country"] = country
                return self._json(200, {
                    "ok": True,
                    "stage": out.get("stage"),
                    "message": out.get("message", ""),
                    "mobile_masked": (mobile[:3] + "****" + mobile[-4:]
                                      if len(mobile) >= 7 else ""),
                })
            if path == "/login/code":
                mobile = MobileState.get("mobile") or str(body.get("mobile") or "")
                code = str(body.get("code") or "").strip()
                session = flow.submit(mobile, code)
                client.session.cookies.update(session.cookies)
                try:
                    client.session.save()
                except Exception:
                    pass
                http = getattr(client, "http", None)
                if http is not None:
                    http.cookies.update(session.cookies)
                STATE["client"] = client
                MobileState["mobile"] = ""
                return self._json(200, {"ok": True, "stage": "done",
                                        "logged_in": client.session.has_login(),
                                        "cookies": len(client.session.cookies)})
            if path == "/login/verify":
                return self._json(200, {
                    "ok": False,
                    "message": "滑块流程已废弃：现在直接走手机号 + 短信（见 /login）"})
            return self._json(404, {"ok": False, "message": "not found: %s" % path})
        except LoginError as e:
            return self._json(200, {"ok": False, "message": str(e),
                                    "hint": e.hint, "code": e.code})
        except Exception as e:
            return self._json(200, {"ok": False, "message": "upstream error: %s" % e})

    # -- chat ------------------------------------------------------------ #
    def _chat(self, body: dict[str, Any]) -> None:
        model = str(body.get("model") or "doubao")
        if model not in MODELS:
            return self._json(400, {"error": {"message": "unknown model %r" % model,
                                              "type": "bad_request"}})
        prompt, images = flatten_messages(body.get("messages") or [])
        if not prompt and not images:
            return self._json(400, {"error": {"message": "empty messages", "type": "bad_request"}})
        if images:
            return self._json(400, {"error": {
                "message": "image inputs are not wired yet: upload support lands with /v1/images",
                "type": "not_implemented"}})

        cli = get_client()
        need = MODELS[model]["need_deep_think"]
        cid = "chatcmpl-" + uuid.uuid4().hex[:24]
        created = int(time.time())
        conv = str(body.get("conversation_id") or "")
        bot = str(body.get("bot_id") or "")
        # Replay the stored transcript: the upstream does not recall turns by id.
        history = history_for(conv)
        STATE["requests"] += 1

        if not body.get("stream"):
            try:
                result = cli.chat(prompt, need_deep_think=need, conversation_id=conv,
                                  bot_id=bot, history=history)
            except DoubaoError as e:
                return self._json(503 if isinstance(e, (NotLoggedIn, RiskControl)) else 502,
                                  {"error": e.as_dict()})
            conv_id = result.conversation_id or conv
            remember(conv_id, "user", prompt)
            remember(conv_id, "assistant", result.text)
            message: dict[str, Any] = {"role": "assistant", "content": result.text}
            if result.thinking:
                message["reasoning_content"] = result.thinking
            if conv_id:
                message["conversation_id"] = conv_id
            return self._json(200, {
                "id": cid, "object": "chat.completion", "created": created, "model": model,
                "conversation_id": conv_id,
                "choices": [{"index": 0, "message": message, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
            })

        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("X-Accel-Buffering", "no")
        self.send_header("Connection", "close")
        self.end_headers()

        def chunk(delta: dict[str, Any], finish: str | None = None) -> bytes:
            return _sse({"id": cid, "object": "chat.completion.chunk", "created": created,
                         "model": model,
                         "choices": [{"index": 0, "delta": delta, "finish_reason": finish}]})

        answered = ""
        conv_id = conv
        try:
            self.wfile.write(chunk({"role": "assistant"}))
            stream: Iterator[Any] = cli.chat_stream(prompt, need_deep_think=need,
                                                    conversation_id=conv, bot_id=bot,
                                                    history=history)
            for ev in stream:
                text = getattr(ev, "text", "") or ""
                think = getattr(ev, "thinking", "") or ""
                # A block type other than the text one is reasoning, even when the
                # payload text arrives in the same field.
                blocks = getattr(ev, "block_types", None) or []
                if text and blocks and all(b != im.BLOCK_TEXT for b in blocks):
                    think, text = text, ""
                if getattr(ev, "conversation_id", ""):
                    conv_id = ev.conversation_id
                if think:
                    self.wfile.write(chunk({"reasoning_content": think}))
                if text:
                    answered += text
                    self.wfile.write(chunk({"content": text}))
            self.wfile.write(chunk({}, "stop"))
        except (BrokenPipeError, ConnectionResetError):
            remember(conv_id, "user", prompt)
            remember(conv_id, "assistant", answered)
            return
        except DoubaoError as e:
            self.wfile.write(_sse({"error": e.as_dict()}))
        finally:
            remember(conv_id, "user", prompt)
            remember(conv_id, "assistant", answered)
            try:
                self.wfile.write(b"data: [DONE]\n\n")
                self.wfile.flush()
            except Exception:
                pass


def serve(host: str = "127.0.0.1", port: int = 9090) -> None:
    httpd = ThreadingHTTPServer((host, port), Handler)
    httpd.daemon_threads = True
    print("doubao2api-client listening on http://%s:%d" % (host, port))
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
