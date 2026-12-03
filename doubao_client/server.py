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

    def log_message(self, fmt: str, *args: Any) -> None:  # quieter default logging
        print("[%s] %s" % (self.log_date_time_string(), fmt % args))

    # -- routes ---------------------------------------------------------- #
    def do_GET(self) -> None:  # noqa: N802
        path = self.path.split("?")[0].rstrip("/") or "/"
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
