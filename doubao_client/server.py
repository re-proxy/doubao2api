"""OpenAI-compatible HTTP surface (stdlib only: no FastAPI, no browser).

Endpoints
    GET  /health
    GET  /auth/status
    GET  /v1/models
    POST /v1/chat/completions        (stream + non-stream)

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

from .client import DoubaoClient, DoubaoError, NotLoggedIn, RiskControl
from .session import Session

MODELS = {
    "doubao": {"need_deep_think": 0, "label": "quick"},
    "doubao-pro": {"need_deep_think": 0, "label": "quick (alias)"},
    "doubao-think": {"need_deep_think": 1, "label": "think (reasoning trace)"},
    "doubao-expert": {"need_deep_think": 3, "label": "expert (deep reasoning)"},
}

API_KEY = os.environ.get("DOUBAO_API_KEY", "")
STATE: dict[str, Any] = {"client": None, "started": time.time(), "requests": 0, "lock": threading.Lock()}

# QR login park: one in-flight ticket at a time, refreshed on expiry.
QR_STATE: dict[str, Any] = {"login": None, "ticket": "", "png": b"", "expires": 0.0,
                            "lock": threading.Lock()}


def _new_qr_login(session: Session | None = None) -> Any:
    from .auth import QRLogin

    return QRLogin(session)


LOGIN_PAGE = """<!doctype html><meta charset="utf-8">
<title>doubao2api-client · 登录</title>
<style>
 body{font:15px/1.6 system-ui,sans-serif;margin:0;display:grid;place-items:center;min-height:100vh;background:#0f1115;color:#e6e6e6}
 .card{background:#171a21;padding:28px 32px;border-radius:14px;text-align:center;max-width:420px}
 img{width:320px;height:320px;background:#fff;border-radius:10px;padding:10px}
 h1{font-size:17px;font-weight:600;margin:0 0 14px}
 .s{margin-top:14px;font-size:13px;color:#9aa0aa;word-break:break-all}
 </style>
<div class="card">
  <h1>用豆包 App 扫码登录</h1>
  <img id="qr" src="/login/qr?format=png&t=__T__" alt="二维码">
  <div class="s" id="s">等待扫码…（二维码约 60 秒过期，过期自动刷新）</div>
</div>
<script>
 let ticket = "", tries = 0;
 async function tick(){
   const r = await fetch('/login/status' + (ticket ? '?ticket=' + encodeURIComponent(ticket) : ''));
   const j = await r.json();
   if (j.ticket && j.ticket !== ticket){ ticket = j.ticket; }
   if (j.status === 'expired' || j.reload){
     tries++; if (tries > 8){ document.getElementById('s').textContent = '多次过期，请刷新页面'; return; }
     document.getElementById('qr').src = '/login/qr?format=png&t=' + Date.now();
   }
   document.getElementById('s').textContent = j.message || j.status;
   if (j.status === 'confirmed'){
     document.getElementById('s').textContent = '登录成功，正在保存会话…';
     return;
   }
   setTimeout(tick, 1800);
 }
 tick();
</script>
"""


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
        """Login endpoints: no bearer needed when the caller is on this machine."""
        if self._authorized():
            return True
        host = (self.client_address or ("",))[0]
        return host in ("127.0.0.1", "::1", "localhost")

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
        if path in ("/login", "/login/qr", "/login/status"):
            if not self._authed_or_loopback():
                return self._json(401, {"error": {"message": "invalid api key", "type": "auth"}})
            if path == "/login":
                html = LOGIN_PAGE.replace("__T__", str(int(time.time()))).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(html)))
                self.end_headers()
                return self.wfile.write(html)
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
            })
        if not self._require_auth():
            return
        if path == "/v1/models":
            return self._json(200, {"object": "list", "data": [
                {"id": mid, "object": "model", "created": 0, "owned_by": "doubao",
                 "description": meta["label"]} for mid, meta in MODELS.items()]})
        if path == "/auth/status":
            return self._json(200, get_client().health())
        self._json(404, {"error": {"message": "not found: %s" % path, "type": "not_found"}})

    def do_POST(self) -> None:  # noqa: N802
        path = self.path.split("?")[0].rstrip("/") or "/"
        if not self._require_auth():
            return
        if path != "/v1/chat/completions":
            return self._json(404, {"error": {"message": "not found: %s" % path, "type": "not_found"}})
        try:
            length = int(self.headers.get("content-length") or 0)
            body = json.loads(self.rfile.read(length) or b"{}")
        except Exception as e:
            return self._json(400, {"error": {"message": "bad json: %s" % e, "type": "bad_request"}})
        self._chat(body)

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
        STATE["requests"] += 1

        if not body.get("stream"):
            try:
                result = cli.chat(prompt, need_deep_think=need, conversation_id=conv, bot_id=bot)
            except DoubaoError as e:
                return self._json(503 if isinstance(e, (NotLoggedIn, RiskControl)) else 502,
                                  {"error": {"message": str(e), "type": e.kind, "code": e.code}})
            message: dict[str, Any] = {"role": "assistant", "content": result.text}
            if result.thinking:
                message["reasoning_content"] = result.thinking
            if result.conversation_id:
                message["conversation_id"] = result.conversation_id
            return self._json(200, {
                "id": cid, "object": "chat.completion", "created": created, "model": model,
                "conversation_id": result.conversation_id,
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

        try:
            self.wfile.write(chunk({"role": "assistant"}))
            stream: Iterator[Any] = cli.chat_stream(prompt, need_deep_think=need,
                                                    conversation_id=conv, bot_id=bot)
            for ev in stream:
                if ev.think:
                    self.wfile.write(chunk({"reasoning_content": ev.think}))
                if ev.text:
                    self.wfile.write(chunk({"content": ev.text}))
            self.wfile.write(chunk({}, "stop"))
        except (BrokenPipeError, ConnectionResetError):
            return
        except DoubaoError as e:
            self.wfile.write(_sse({"error": {"message": str(e), "type": e.kind, "code": e.code}}))
        finally:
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
