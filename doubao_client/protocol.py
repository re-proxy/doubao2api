"""Doubao desktop-client protocol bindings (browserless).

Provenance of every constant in this module: assets unpacked from the official
Doubao PC client 2.37.18 (see tools/extract_assets.py and PROVENANCE.md).
"""

from __future__ import annotations

import json
import time
import uuid
from dataclasses import dataclass, field
from enum import IntEnum
from typing import Any, Iterable


class EventType(IntEnum):
    """SSE `event_type` values (client: ef.Bx.*)."""

    HEARTBEAT = 1
    CMPL = 2001          # completion chunk
    ACK = 2002           # message ack (carries conversation_id)
    FIN = 2003           # stream finished
    CMD = 2004
    ERR = 2005
    VERBOSE = 2010       # routing / token metadata


class ContentType(IntEnum):
    """`content_type` / block types seen in CMPL payloads."""

    TEXT = 2001
    SUGGEST = 2002
    LOADING = 2003
    MUSIC_INPUT = 2005
    SEARCH_TEXT = 2008
    IMAGE_INPUT = 2009
    IMAGE_OUTPUT = 2010
    VIDEO_INPUT = 2020
    VIDEO_OUTPUT = 2021
    TEXT_V2 = 10000
    SEARCH_RESULT = 10025
    ATTACHMENT = 10052
    THINK = 10040


# Block types that carry the visible answer / the reasoning trace.
THINK_CONTENT_TYPES = {int(ContentType.THINK): "think", int(ContentType.SEARCH_TEXT): "think"}
TEXT_CONTENT_TYPES = {int(ContentType.TEXT): "text", int(ContentType.TEXT_V2): "text"}


def deep_think_flags(need_deep_think: int) -> tuple[bool, bool]:
    """Map the OpenAI-facing mode flag to (use_deep_think, use_auto_cot).

    0 = quick, 1 = think, 3 = expert -- the same switch the client exposes in
    its mode picker (completion_option.use_deep_think / use_auto_cot).
    """
    if need_deep_think == 3:
        return True, True
    if need_deep_think == 1:
        return True, False
    return False, False


def new_local_id() -> str:
    return "%d_%s" % (int(time.time() * 1000), uuid.uuid4().hex)


def text_block(text: str) -> dict[str, Any]:
    """A plain user text message (content_type 2001, JSON-encoded content)."""
    return {
        "content": json.dumps({"text": text}, ensure_ascii=False),
        "content_type": int(ContentType.TEXT),
        "attachments": [],
        "references": [],
    }


def image_block(url: str, key: str = "", width: int = 0, height: int = 0, size: int = 0) -> dict[str, Any]:
    """An uploaded image reference inside an attachment block."""
    return {
        "type": 1,
        "identifier": uuid.uuid4().hex,
        "image": {
            "key": key,
            "url": url,
            "width": width,
            "height": height,
            "size": size,
        },
        "parse_state": 1,
        "review_state": 1,
        "upload_status": 1,
        "progress": 100,
        "src": "",
    }


def file_block(uri: str, name: str, size: int, file_ext: str) -> dict[str, Any]:
    """An uploaded document reference (attachment type 3)."""
    return {
        "type": 3,
        "identifier": uuid.uuid4().hex,
        "file": {
            "uri": uri,
            "url": "",
            "file_type": 0,
            "name": name,
            "size": size,
            "file_ext": file_ext,
        },
        "parse_state": 1,
        "review_state": 1,
        "upload_status": 1,
        "progress": 100,
        "src": "",
    }


def attachment_block(attachments: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "content": json.dumps({"attachment_block": {"attachments": attachments},
                               "pc_event_block": ""}, ensure_ascii=False),
        "content_type": int(ContentType.ATTACHMENT),
        "attachments": [],
        "references": [],
    }


def chat_body(
    text: str,
    *,
    need_deep_think: int = 0,
    images: Iterable[dict[str, Any]] = (),
    files: Iterable[dict[str, Any]] = (),
    conversation_id: str = "",
    bot_id: str = "",
) -> dict[str, Any]:
    """Build the /samantha/chat/completion request body.

    Mirrors the payload the desktop client sends: a `messages` list whose
    entries are content blocks, plus a `completion_option` switch block.
    """
    use_deep_think, use_auto_cot = deep_think_flags(need_deep_think)

    blocks: list[dict[str, Any]] = []
    atts = list(images) + list(files)
    if atts:
        blocks.append(attachment_block(atts))
    if text:
        blocks.append(text_block(text))

    body: dict[str, Any] = {
        "messages": blocks,
        "completion_option": {
            "is_regen": False,
            "with_suggest": True,
            "need_create_conversation": not bool(conversation_id),
            "launch_stage": 1,
            "is_replace": False,
            "is_delete": False,
            "is_ai_playground": False,
            "memory_type": 2,
            "message_from": 0,
            "use_deep_think": use_deep_think,
            "use_auto_cot": use_auto_cot,
            "resend_for_regen": False,
            "enable_commerce_credit": False,
        },
        "evaluate_option": {"web_ab_params": ""},
        "local_conversation_id": conversation_id or new_local_id(),
        "local_message_id": new_local_id(),
    }
    if conversation_id:
        body["conversation_id"] = conversation_id
    if bot_id:
        body["bot_id"] = bot_id
    return body


# --------------------------------------------------------------------------- #
# SSE parsing
# --------------------------------------------------------------------------- #

@dataclass
class StreamEvent:
    """One decoded SSE frame from the completion stream."""

    event_type: int = 0
    event_id: str = "0"
    raw_data: str = ""
    payload: dict[str, Any] = field(default_factory=dict)

    # Derived, filled by `decode`
    text: str = ""
    think: str = ""
    content_type: int = 0
    conversation_id: str = ""
    error_code: int = 0
    error_message: str = ""
    is_final: bool = False
    raw: dict[str, Any] = field(default_factory=dict)


def _json_maybe(value: Any) -> Any:
    if isinstance(value, str):
        try:
            return json.loads(value)
        except Exception:
            return value
    return value


def _extract_texts(content: Any) -> tuple[str, str]:
    """Pull (text, think) out of a `message.content` value.

    The client sends `content` as a JSON *string*; different content types use
    different keys. We stay tolerant: unknown shapes simply yield nothing.
    """
    content = _json_maybe(content)
    if not isinstance(content, dict):
        return "", ""
    text = ""
    think = ""
    for key in ("text", "content", "answer"):
        v = content.get(key)
        if isinstance(v, str):
            text += v
    for key in ("think", "thinking", "reasoning_content", "think_text"):
        v = content.get(key)
        if isinstance(v, str):
            think += v
    return text, think


def decode_event(frame: dict[str, Any]) -> StreamEvent:
    """Decode one `data: {...}` frame of the completion stream."""
    ev = StreamEvent(raw=frame)
    try:
        ev.event_type = int(frame.get("event_type") or 0)
    except (TypeError, ValueError):
        ev.event_type = 0
    ev.event_id = str(frame.get("event_id") or "0")
    ev.raw_data = frame.get("event_data") or ""
    ev.payload = _json_maybe(ev.raw_data) if ev.raw_data else {}
    if not isinstance(ev.payload, dict):
        ev.payload = {}

    payload = ev.payload
    # `code` is numeric on the normal path but the gateway sends strings like
    # "Internal" together with `ErrorX:code=710012000 ...` in the message.
    raw_code = payload.get("code")
    if isinstance(raw_code, int):
        ev.error_code = raw_code
    elif isinstance(raw_code, str):
        if raw_code.isdigit():
            ev.error_code = int(raw_code)
        else:
            import re as _re
            m = _re.search(r"code=(\d{4,})", str(payload.get("message") or ""))
            if m:
                ev.error_code = int(m.group(1))
            else:
                ev.error_code = 1  # unknown upstream failure, but still a failure
        ev.error_message = str(payload.get("message") or raw_code)[:500]
    elif raw_code:
        ev.error_code = 1
        ev.error_message = str(raw_code)[:500]

    if ev.error_code and not ev.error_message:
        ev.error_message = str(payload.get("message") or "")[:500]

    msg = payload.get("message")
    if isinstance(msg, dict):
        ctype = msg.get("content_type") or msg.get("block_type") or 0
        try:
            ev.content_type = int(ctype)
        except Exception:
            ev.content_type = 0
        text, think = _extract_texts(msg.get("content"))
        # content_type decides which channel the delta belongs to
        if ev.content_type in THINK_CONTENT_TYPES:
            ev.think = text + think
        elif ev.content_type in TEXT_CONTENT_TYPES or (text and not think):
            ev.text = text
            if think:
                ev.think = think
        else:
            ev.text = text
            ev.think = think
        ev.conversation_id = str(msg.get("conversation_id") or payload.get("conversation_id") or "")

    if not ev.conversation_id:
        ev.conversation_id = str(payload.get("conversation_id") or "")

    ev.is_final = ev.event_type == int(EventType.FIN)
    return ev


def iter_sse_frames(lines: Iterable[str]) -> Iterable[dict[str, Any]]:
    """Yield decoded JSON `data:` frames from an SSE line iterator."""
    for line in lines:
        line = line.strip()
        if not line or not line.startswith("data:"):
            continue
        body = line[5:].strip()
        if not body or body == "[DONE]":
            continue
        try:
            frame = json.loads(body)
        except Exception:
            continue
        if isinstance(frame, dict):
            yield frame
