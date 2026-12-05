"""The client's real chat protocol: ``POST /chat/completion``.

Replaces the earlier `/samantha/chat/completion` implementation, which turned out
to be a side endpoint: it answers, but always returns ``conversation_id = 0`` and
never emits a reasoning channel.

Everything here is derived from the desktop client's own IM engine
(``biz.pak`` entry ``e02730_2735``, module ``../../im-sdk/protocol/src/transform/
uplink.ts``) and verified against the live service — see
``docs/CLIENT_PROTOCOL.md`` for the shape table and the failure modes.
"""

from __future__ import annotations

import json
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Iterable, Iterator

# The endpoint the client actually uses.
CHAT_PATH = "/chat/completion"

# Default bot; the same value the client sends for the main chat surface.
DEFAULT_BOT_ID = "7338286299411103781"

# block_type values. 10000 is the assistant's visible text. Other types (e.g.
# 10040 in the legacy protocol) carry reasoning; the client-side default is to
# treat any non-text block type as thinking.
BLOCK_TEXT = 10000
BLOCK_THINK = 10040

# patch_object values inside a delta frame.
PATCH_TEXT = 1
PATCH_TTS = 111      # mirror of the text for TTS; must be ignored
PATCH_EXT = 50

# message_status: 1 = a normal user message, 0 = an assistant message being
# replayed as history (verified: the server accepts and honours both).
STATUS_AVAILABLE = 1
STATUS_FROM_ASSISTANT = 0


def local_id() -> str:
    """`<epoch_ms>_<uuid hex>` — the client's local id format."""
    return "%d_%s" % (int(time.time() * 1000), uuid.uuid4().hex)


def text_block(text: str, block_type: int = BLOCK_TEXT) -> dict[str, Any]:
    """A user text block.

    Both halves matter and were verified live:
      * the payload must sit in ``content`` (not ``content_obj``);
      * it must be ``{"text_block": {"text": ...}}`` (not a bare ``{"text": ...}``).

    Getting either wrong does **not** raise: the server accepts the request and
    replies with a greeting, because it silently drops the block it cannot read.
    """
    return {"block_type": block_type, "content": {"text_block": {"text": text}}}


def chat_body(text: str, *, conversation_id: str = "", bot_id: str = DEFAULT_BOT_ID,
              need_deep_think: int = 0, images: Iterable[dict[str, Any]] = (),
              files: Iterable[dict[str, Any]] = (), answer_with_suggest: bool = False,
              extra_blocks: Iterable[dict[str, Any]] = (),
              history: Iterable[tuple[str, str]] = ()) -> dict[str, Any]:
    """Build the uplink body (``createChatQueryUplinkBody()`` equivalent).

    Multi-turn is **not** achieved by ``conversation_id`` alone: verified live,
    the model then answers as if it had never seen the earlier turns (and says so
    when asked). The history has to be re-sent as entries in ``messages`` —
    user turns with ``message_status`` 1 and assistant turns with 0.

    ``history`` takes ``(role, text)`` pairs where role is "user" or "assistant".
    """
    now = int(time.time() * 1000)
    messages: list[dict[str, Any]] = []
    for role, past in history:
        if not past:
            continue
        messages.append({
            "local_message_id": local_id(),
            "content_block": [text_block(past)],
            "message_status": STATUS_AVAILABLE if role == "user" else STATUS_FROM_ASSISTANT,
        })

    blocks: list[dict[str, Any]] = list(extra_blocks)
    blocks.extend(images)
    blocks.extend(files)
    blocks.append(text_block(text))
    messages.append({
        "local_message_id": local_id(),
        "content_block": blocks,
        "message_status": STATUS_AVAILABLE,
    })

    return {
        "client_meta": {
            "local_conversation_id": local_id(),
            "conversation_id": conversation_id,
            "bot_id": bot_id,
            "last_section_id": "",
            "last_message_index": 0,
            "local_permissions": [],
        },
        "messages": messages,
        "option": {
            "send_message_scene": "",
            "create_time_ms": now,
            "collect_id": "",
            "is_audio": False,
            "answer_with_suggest": answer_with_suggest,
            "tts_switch": False,
            "need_deep_think": need_deep_think,
            "click_clear_context": False,
            "from_suggest": False,
            "is_regen": False,
            "is_replace": False,
            "is_from_click_option": False,
            "is_from_click_softlink": False,
            "disable_sse_cache": False,
            "select_text_action": "",
            "is_select_text": False,
            "resend_for_regen": False,
            "scene_type": 0,
            "unique_key": uuid.uuid4().hex,
            "start_seq": 0,
            "need_create_conversation": not bool(conversation_id),
            "regen_query_id": [],
            "edit_query_id": [],
            "regen_instruction": "",
        },
    }


# --------------------------------------------------------------------------- #
# stream decoding
# --------------------------------------------------------------------------- #

@dataclass
class Delta:
    """One decoded frame from /chat/completion."""

    kind: str = "other"          # ack | text | suggest | finish | error | other
    text: str = ""
    conversation_id: str = ""
    message_id: str = ""
    error_code: int = 0
    error_message: str = ""
    suggestions: list[str] = field(default_factory=list)
    block_types: list[int] = field(default_factory=list)
    raw: dict[str, Any] = field(default_factory=dict)


def _blocks_from(value: Any) -> list[dict[str, Any]]:
    """Collect content_block entries out of a nested patch/content payload."""
    out: list[dict[str, Any]] = []
    if isinstance(value, dict):
        blk = value.get("content_block")
        if isinstance(blk, list):
            out.extend(b for b in blk if isinstance(b, dict))
        for key in ("patch_value", "content"):
            if key in value:
                out.extend(_blocks_from(value[key]))
    return out


def _text_of(block: dict[str, Any]) -> str:
    content = block.get("content")
    if isinstance(content, dict):
        tb = content.get("text_block")
        if isinstance(tb, dict) and isinstance(tb.get("text"), str):
            return tb["text"]
        if isinstance(content.get("text"), str):
            return content["text"]
    return ""


def _suggests(frame: dict[str, Any]) -> list[str]:
    """`sp_v2` carries a JSON list of suggestion objects."""
    found: list[str] = []
    for op in frame.get("patch_op") or []:
        pv = (op or {}).get("patch_value") or {}
        ext = pv.get("ext") or {}
        raw = ext.get("sp_v2")
        if not isinstance(raw, str):
            continue
        try:
            items = json.loads(raw)
        except Exception:
            continue
        for item in items if isinstance(items, list) else []:
            text = (item or {}).get("content")
            if isinstance(text, str) and text.strip():
                found.append(text.strip())
    return found


def decode(frame: dict[str, Any]) -> Delta:
    """Decode one SSE `data:` object of /chat/completion."""
    d = Delta(raw=frame)
    if not frame:
        return d

    # errors come back as a flat object, before any message
    if frame.get("error_code"):
        d.kind = "error"
        d.error_code = int(frame["error_code"])
        d.error_message = str(frame.get("error_msg") or "")[:300]
        return d

    meta = frame.get("ack_client_meta")
    if isinstance(meta, dict):
        d.conversation_id = str(meta.get("conversation_id") or "")
        if d.conversation_id:
            d.kind = "ack"
            return d

    # the very first chunk puts the opening text under `content`
    for block in _blocks_from({"content": frame.get("content")}):
        bt = block.get("block_type")
        if isinstance(bt, int):
            d.block_types.append(bt)
        d.text += _text_of(block)

    for op in frame.get("patch_op") or []:
        if not isinstance(op, dict):
            continue
        pv = op.get("patch_value") or {}
        if op.get("patch_object") == PATCH_TTS:
            continue                       # TTS mirror duplicates the text
        for block in _blocks_from(pv):
            bt = block.get("block_type")
            if isinstance(bt, int):
                d.block_types.append(bt)
            d.text += _text_of(block)

    d.suggestions = _suggests(frame)

    mid = frame.get("message_id")
    if isinstance(mid, str):
        d.message_id = mid

    if frame.get("end_type") is not None:
        d.kind = "finish" if frame.get("end_type") == 1 else "other"

    if d.text:
        d.kind = "text"
    elif d.suggestions:
        d.kind = "suggest"
    return d


def iter_frames(resp: Any, decode_errors: str = "replace") -> Iterator[dict[str, Any]]:
    """Yield JSON payloads from a requests streaming response of this endpoint."""
    buf = b""
    for chunk in resp.iter_content(chunk_size=None):
        if not chunk:
            continue
        buf += chunk
        while b"\n" in buf:
            line, buf = buf.split(b"\n", 1)
            line = line.strip()
            if not line or not line.startswith(b"data:"):
                continue
            body = line[5:].strip()
            if not body or body == b"[DONE]":
                continue
            try:
                obj = json.loads(body.decode("utf-8", decode_errors))
            except Exception:
                continue
            if isinstance(obj, dict):
                yield obj
    if buf.strip().startswith(b"data:"):
        body = buf.strip()[5:].strip()
        try:
            obj = json.loads(body.decode("utf-8", decode_errors))
        except Exception:
            return
        if isinstance(obj, dict):
            yield obj
