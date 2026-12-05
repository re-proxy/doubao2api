"""Block-level stream protocol (proto_version = 2).

The client negotiates the protocol *at runtime*: the first SSE event may be a
VERSION event, after which every piece arrives as a BLOCKLIST of blocks:

    {"blocks": [{
        "id": <block id>, "content_type": <int>, "content": {...},   // parsed to content_obj
        "pid": <parent>, "meta_infos": [...],
        "reset": <bool>, "is_finish": <bool>, "deleted": <bool>
    }]}

and each block carries a *type* rather than a flat string. That is why the
plain-text path only ever produced visible words: reasoning, search, suggestions
and attachments are simply other content_types in the same stream.

Reference (from the bundle, e06680_7421.js):
    {is_delta, id, content_type, content_obj, meta_infos, parent_id,
     reset_block, finish_block, delete_block}
    VERSION_NORAML = 1, VERSION_BLOCK = 2   (cJ module)

A block is merged into the message by id; `reset=1` replaces it, `is_finish=1`
closes it, `deleted=1` removes it.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from enum import IntEnum
from typing import Any, Iterable, Iterator

from . import im_protocol as im


class ProtoVersion(IntEnum):
    """`proto_version` values the server can announce."""

    UNKNOWN = 0
    NORMAL = 1      # flat text deltas
    BLOCK = 2       # block list (reasoning, search, suggestions, attachments)


# content_type values we know about. The bundle shows SAMANTHA_SUGGEST and the
# block/text split; anything not listed is treated as "other" and still kept.
class BlockType(IntEnum):
    TEXT = im.BLOCK_TEXT            # 10000
    THINK = im.BLOCK_THINK          # 10040
    SEARCH_RESULT = 10025
    ATTACHMENT = 10052
    SUGGEST = 2002


def _blocks_of(frame: dict[str, Any]) -> list[dict[str, Any]]:
    """Find the block list in a BLOCKLIST event (tolerant of nesting)."""
    for key in ("blocks",):
        value = frame.get(key)
        if isinstance(value, list):
            return [b for b in value if isinstance(b, dict)]
    for key in ("data", "content", "payload"):
        inner = frame.get(key)
        if isinstance(inner, dict):
            found = _blocks_of(inner)
            if found:
                return found
        elif isinstance(inner, str):
            try:
                parsed = json.loads(inner)
            except Exception:
                continue
            if isinstance(parsed, dict):
                found = _blocks_of(parsed)
                if found:
                    return found
    return []


def _content_of(block: dict[str, Any]) -> Any:
    """Client stores `content` and parses it into `content_obj`."""
    value = block.get("content_obj")
    if value is None:
        value = block.get("content")
    if isinstance(value, str):
        try:
            return json.loads(value)
        except Exception:
            return value
    return value


@dataclass
class Block:
    """One protocol block, normalised the way the client does."""

    id: str = ""
    content_type: int = 0
    content_obj: Any = None
    parent_id: str = ""
    meta_infos: list[Any] = field(default_factory=list)
    reset: bool = False
    finish: bool = False
    deleted: bool = False

    @property
    def is_text(self) -> bool:
        return self.content_type in (int(BlockType.TEXT), 0)

    @property
    def is_think(self) -> bool:
        return self.content_type == int(BlockType.THINK)

    def text(self) -> str:
        """Best-effort visible string for this block."""
        obj = self.content_obj
        if isinstance(obj, str):
            return obj
        if isinstance(obj, dict):
            for key in ("text_block", "text"):
                value = obj.get(key)
                if isinstance(value, dict):
                    inner = value.get("text")
                    if isinstance(inner, str):
                        return inner
                elif isinstance(value, str):
                    return value
        return ""


def parse_blocks(frame: dict[str, Any]) -> list[Block]:
    out: list[Block] = []
    for raw in _blocks_of(frame):
        obj = _content_of(raw)
        # a text payload may itself be {"text_block": {"text": ...}}
        out.append(Block(
            id=str(raw.get("id") or ""),
            content_type=int(raw.get("content_type") or 0),
            content_obj=obj,
            parent_id=str(raw.get("pid") or raw.get("parent_id") or ""),
            meta_infos=list(raw.get("meta_infos") or []),
            reset=bool(raw.get("reset")),
            finish=bool(raw.get("is_finish")),
            deleted=bool(raw.get("deleted")),
        ))
    return out


class MessageAssembler:
    """Merge blocks into one message, the way the client's pipe manager does."""

    def __init__(self) -> None:
        self.blocks: dict[str, Block] = {}
        self.order: list[str] = []

    def apply(self, blocks: Iterable[Block]) -> dict[str, str]:
        """Apply a batch; returns {channel: new_text} for this batch."""
        delta: dict[str, str] = {"text": "", "think": ""}
        for block in blocks:
            key = block.id or ("anon-%d" % len(self.order))
            if block.deleted:
                self.blocks.pop(key, None)
                if key in self.order:
                    self.order.remove(key)
                continue
            if block.reset or key not in self.blocks:
                self.blocks[key] = block
                if key not in self.order:
                    self.order.append(key)
                piece = block.text()
            else:
                # delta: text blocks append, others replace their payload
                prev = self.blocks[key]
                piece = block.text()
                if block.is_text or block.is_think:
                    prev.content_obj = {"text_block": {
                        "text": (prev.text() + piece)}}
                else:
                    prev.content_obj = block.content_obj
                self.blocks[key] = Block(
                    id=prev.id, content_type=block.content_type or prev.content_type,
                    content_obj=prev.content_obj, parent_id=prev.parent_id,
                    meta_infos=block.meta_infos or prev.meta_infos,
                    reset=False, finish=block.finish, deleted=False)
                piece = ""          # already merged, not new text
            if not piece:
                continue
            if block.is_think:
                delta["think"] += piece
            elif block.is_text:
                delta["text"] += piece
        return delta

    def text(self, channel: str = "text") -> str:
        parts = []
        for key in self.order:
            block = self.blocks.get(key)
            if not block:
                continue
            if channel == "think" and not block.is_think:
                continue
            if channel == "text" and not block.is_text:
                continue
            parts.append(block.text())
        return "".join(parts)

    def types(self) -> dict[int, int]:
        out: dict[int, int] = {}
        for block in self.blocks.values():
            out[block.content_type] = out.get(block.content_type, 0) + 1
        return out


@dataclass
class BlockDelta:
    """What a caller of the block stream receives per frame."""

    kind: str = "other"        # version | blocks | text | think | finish | error | other
    text: str = ""
    think: str = ""
    conversation_id: str = ""
    proto_version: int = 0
    block_types: list[int] = field(default_factory=list)
    error_code: int = 0
    error_message: str = ""
    raw: dict[str, Any] = field(default_factory=dict)


def decode_block_frame(frame: dict[str, Any], version: int = 0) -> BlockDelta:
    """Decode one frame when the stream is in block mode."""
    d = BlockDelta(raw=frame, proto_version=version)
    if not frame:
        return d

    if frame.get("error_code"):
        d.kind = "error"
        d.error_code = int(frame["error_code"])
        d.error_message = str(frame.get("error_msg") or "")[:300]
        return d

    # VERSION negotiation
    ver = frame.get("proto_version")
    if ver is not None:
        try:
            d.proto_version = int(ver)
        except Exception:
            d.proto_version = int(ProtoVersion.UNKNOWN)
        d.kind = "version"
        return d

    meta = frame.get("ack_client_meta")
    if isinstance(meta, dict) and meta.get("conversation_id"):
        d.conversation_id = str(meta["conversation_id"])

    blocks = parse_blocks(frame)
    if blocks:
        d.block_types = [b.content_type for b in blocks]
        for b in blocks:
            piece = b.text()
            if not piece:
                continue
            if b.is_think:
                d.think += piece
            else:
                d.text += piece
        if d.text or d.think:
            d.kind = "text" if d.text else "think"
        else:
            d.kind = "blocks"
        return d

    if frame.get("end_type") is not None:
        d.kind = "finish" if frame.get("end_type") == 1 else "other"
    return d


def iter_block_stream(resp: Any) -> Iterator[dict[str, Any]]:
    return im.iter_frames(resp)
