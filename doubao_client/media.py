"""Image and video generation over the web samantha endpoints.

Both capabilities share the same SSE protocol as chat (``event_type``-framed
events) but have their own payload shapes and output content types:

    images   POST /samantha/chat/completion   content_type 2009 on input
             output frames: content_type 2010 (``data[]`` with image URLs)
                            or 2074 (``creations[].image``)
    video    POST /chat/completion            chat_ability ability_type 17
             output frames: content_type 2021 (``data[]`` with video URLs) or
             an async task id in ``fin_reason.async_task.id``; poll
             POST /samantha/chat/async/stream   {task_id, event_id: 0}
             until a 2021 frame carries the URL.

The payload shapes mirror what the web client sends (see the Go relay's
api_images.go / api_videos.go, same author).
"""

from __future__ import annotations

import base64
import json
import re
import time
import uuid
from typing import Any

from . import protocol

DEFAULT_IMAGE_MODEL = "Seedream 4.5"
DEFAULT_VIDEO_MODEL = "Seedance 2.0 Mini"

IMAGE_MODELS = [
    "Seedream 5.0",
    "Seedream 5.0 Lite",
    "Seedream 4.5",
    "Seedream 4.0",
]
VIDEO_MODELS = [
    "Seedance 2.5",
    "Seedance 2.0",
    "Seedance 2.0 Mini",
]

IMAGE_PATH = "/samantha/chat/completion"
VIDEO_PATH = "/chat/completion"
ASYNC_POLL_PATH = "/samantha/chat/async/stream"
ARCHIVE_PATH = "/alice/conversation/archive"

# words that mean the task was refused / quota exhausted rather than produced
_BLOCK_PHRASES = (
    "出了点问题", "服务过载", "系统异常",
    "免费次数已用完", "额度用尽", "额度已用尽", "开通豆包专业版",
    "疑似包含侵权", "违规内容", "无法返回该内容", "换个主题再试试",
)
_RATE_PHRASES = ("当前服务访问频繁", "rate limited", "too many requests")
_ACCEPT_PHRASES = (
    "正在为您生成视频", "视频生成好后", "生成好后", "预计等待", "预计等",
    "大约需要", "我会主动发送", "消耗每日免费额度", "本次使用", "视频生成已提交",
)


def new_id() -> str:
    return str(uuid.uuid4())


# --------------------------------------------------------------------------- #
# request bodies
# --------------------------------------------------------------------------- #
def build_image_body(prompt: str, *, model: str = DEFAULT_IMAGE_MODEL,
                     ratio: str = "1:1", style: str = "") -> dict[str, Any]:
    """Payload for ``/samantha/chat/completion`` (images)."""
    prompt = (prompt or "").strip()
    if style and style != "默认":
        prompt = prompt + "\n风格：" + style
    content: dict[str, Any] = {
        "text": prompt,
        "model": model,
        "template_type": "placeholder",
        "use_creation": False,
    }
    if ratio:
        content["ratio"] = ratio
    return {
        "messages": [{
            "content": json.dumps(content, ensure_ascii=False),
            "content_type": 2009,
            "attachments": [],
            "references": [],
            "skill": {
                "skill_type": 3, "skill_type_no_default": 3,
                "skill_id": "3", "skill_id_no_default": "3",
            },
        }],
        "completion_option": {
            "is_regen": False,
            "with_suggest": True,
            "need_create_conversation": True,
            "launch_stage": 1,
            "is_replace": False,
            "is_delete": False,
            "is_ai_playground": False,
            "memory_type": 2,
            "message_from": 0,
            "use_deep_think": False,
            "use_auto_cot": False,
            "resend_for_regen": False,
            "enable_commerce_credit": False,
            "action_bar_skill_id": 3,
        },
        "evaluate_option": {"web_ab_params": ""},
        "local_conversation_id": new_id(),
        "local_message_id": new_id(),
    }


def ability_model(model: str) -> str:
    """Map a human-facing model name to the internal ability identifier."""
    s = (model or "").strip()
    if not s:
        return "seedance_v2.0"
    if s.startswith("seedance_v"):
        return s
    if "2.5" in s:
        return "seedance_v2.5"
    if "Mini" in s or "mini" in s or "fast" in s:
        return "seedance_v2.0_fast"
    if "2.0" in s:
        return "seedance_v2.0"
    return s


def build_video_body(prompt: str, *, model: str = DEFAULT_VIDEO_MODEL,
                     duration: int = 10, ratio: str = "16:9") -> dict[str, Any]:
    """Payload for ``/chat/completion`` with ``chat_ability`` (video)."""
    prompt = (prompt or "").strip()
    if not prompt.startswith("生成视频"):
        prompt = ("生成视频：%s。请直接按比例 %s、时长 %d 秒生成，不要询问确认，立即开始。"
                  % (prompt, ratio or "16:9", duration))
    ability: dict[str, Any] = {"model": ability_model(model), "duration": duration}
    if ratio:
        ability["ratio"] = ratio
    now = time.time()
    now_ms = int(now * 1000)
    return {
        "client_meta": {
            "local_conversation_id": "local_%d" % (int(now * 1000) % 10**16),
            "conversation_id": "",
            "bot_id": "7338286299411103781",
            "last_section_id": "",
            "last_message_index": None,
        },
        "messages": [{
            "local_message_id": new_id(),
            "content_block": [{
                "block_type": 10000,
                "content": {
                    "text_block": {"text": prompt, "icon_url": "",
                                   "icon_url_dark": "", "summary": ""},
                    "pc_event_block": "",
                },
                "block_id": new_id(),
                "parent_id": "",
                "meta_info": [],
                "append_fields": [],
                "is_finish": True,
                "patch_type": 2,
            }],
            "message_status": 0,
        }],
        "option": {
            "send_message_scene": "",
            "create_time_ms": now_ms,
            "collect_id": "",
            "is_audio": False,
            "answer_with_suggest": False,
            "tts_switch": False,
            "need_deep_think": 0,
            "click_clear_context": False,
            "from_suggest": False,
            "is_regen": False,
            "is_replace": False,
            "is_from_click_option": False,
            "disable_sse_cache": False,
            "select_text_action": "",
            "is_select_text": False,
            "resend_for_regen": False,
            "scene_type": 0,
            "unique_key": new_id(),
            "start_seq": 0,
            "need_create_conversation": True,
            "conversation_init_option": {"need_ack_conversation": True},
            "regen_query_id": [],
            "edit_query_id": [],
            "regen_instruction": "",
            "no_replace_for_regen": False,
            "message_from": 0,
            "shared_app_name": "",
            "shared_app_id": "",
            "sse_recv_event_options": {"support_chunk_delta": True},
            "is_ai_playground": False,
            "is_old_user": True,
            "recovery_option": {
                "is_recovery": False,
                "req_create_time_sec": int(now),
                "append_sse_event_scene": 0,
            },
            "message_storage_type": 0,
        },
        "user_context": [],
        "ext": {
            "use_deep_think": "0",
            "fp": "",
            "sub_conv_firstmet_type": "1",
            "collection_id": "",
            "conversation_init_option": json.dumps({"need_ack_conversation": True}),
            "commerce_credit_config_enable": "0",
            "answer_with_suggest": "0",
        },
        "chat_ability": {
            "ability_type": 17,
            "ability_param": json.dumps(ability, ensure_ascii=False),
        },
    }


# --------------------------------------------------------------------------- #
# SSE helpers (event_type / event_data framing)
# --------------------------------------------------------------------------- #
def events_from_text(text: str) -> list[dict[str, Any]]:
    lines = (text or "").splitlines()
    return list(protocol.iter_sse_frames(lines))


def _json_maybe(value: Any) -> Any:
    if isinstance(value, str):
        v = value.strip()
        if not v:
            return None
        try:
            return json.loads(v)
        except Exception:
            return None
    return value


def event_payload(ev: dict[str, Any]) -> dict[str, Any] | None:
    """Unwrap event_data, which may be double-encoded JSON."""
    raw = ev.get("event_data")
    if raw is None:
        return None
    v = raw
    for _ in range(3):
        if isinstance(v, str):
            v = _json_maybe(v)
        else:
            break
    return v if isinstance(v, dict) else None


def message_of(ev: dict[str, Any]) -> dict[str, Any] | None:
    payload = event_payload(ev)
    if not payload:
        return None
    msg = payload.get("message")
    if isinstance(msg, str):
        m = _json_maybe(msg)
        if isinstance(m, dict):
            return m
    elif isinstance(msg, dict):
        return msg
    return payload if payload.get("content_type") is not None else None


def content_of(msg: dict[str, Any]) -> Any:
    raw = msg.get("content")
    if isinstance(raw, (dict, list)):
        return raw
    return _json_maybe(raw)


def collect_text(frames: list[dict[str, Any]]) -> str:
    out: list[str] = []
    for ev in frames:
        if ev.get("event_type") != 2001:
            continue
        msg = message_of(ev)
        if not msg:
            continue
        content = content_of(msg)
        if isinstance(content, str):
            out.append(content)
        elif isinstance(content, dict):
            t = content.get("text")
            if t:
                out.append(t)
            elif isinstance(content.get("delta"), dict) and content["delta"].get("text"):
                out.append(content["delta"]["text"])
            elif content.get("content"):
                out.append(str(content["content"]))
    return "".join(out)


def conversation_id(frames: list[dict[str, Any]]) -> str:
    for ev in frames:
        if ev.get("event_type") != 2001:
            continue
        payload = event_payload(ev)
        if payload:
            cid = payload.get("conversation_id")
            if cid and str(cid) != "0":
                return str(cid)
        msg = message_of(ev)
        if msg and msg.get("conversation_id") and str(msg["conversation_id"]) != "0":
            return str(msg["conversation_id"])
    return ""


# --------------------------------------------------------------------------- #
# URL extraction
# --------------------------------------------------------------------------- #
def _add_url(out: list[str], seen: set[str], url: Any, key: str) -> None:
    if not isinstance(url, str):
        return
    u = url.replace("\\u0026", "&").strip()
    if not u.startswith("http"):
        return
    dedupe = key or u.split("?")[0]
    if dedupe in seen or u in seen:
        return
    seen.add(dedupe)
    seen.add(u)
    out.append(u)


def extract_image_urls(frames: list[dict[str, Any]]) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for ev in frames:
        if ev.get("event_type") != 2001:
            continue
        msg = message_of(ev)
        if not msg:
            continue
        try:
            ctype = int(msg.get("content_type") or 0)
        except Exception:
            ctype = 0
        content = content_of(msg)
        if isinstance(content, str):
            for u in re.findall(r"https?://[^\s\"')]+", content):
                _add_url(out, seen, u, "")
            continue
        if not isinstance(content, dict):
            continue
        if ctype == 2010:
            for item in content.get("data") or []:
                if isinstance(item, dict):
                    _image_candidate(out, seen, item)
        elif ctype == 2074:
            for c in content.get("creations") or []:
                if isinstance(c, dict) and isinstance(c.get("image"), dict):
                    _image_candidate(out, seen, c["image"])
        text = content.get("text")
        if isinstance(text, str):
            for u in re.findall(r"https?://[^\s\"')]+", text):
                _add_url(out, seen, u, "")
    return out


def _image_candidate(out: list[str], seen: set[str], im: dict[str, Any]) -> None:
    key = str(im.get("key") or "")
    for field in ("image_ori", "image_raw", "image_preview", "image_thumb"):
        node = im.get(field)
        if isinstance(node, dict) and node.get("url"):
            _add_url(out, seen, node["url"], key)
            return
    if im.get("url"):
        _add_url(out, seen, im["url"], key)


def extract_video_urls(frames: list[dict[str, Any]]) -> list[dict[str, str]]:
    """Return [{'url': ..., 'cover': ...}] from 2021 frames."""
    out: list[dict[str, str]] = []
    seen: set[str] = set()
    for ev in frames:
        if ev.get("event_type") != 2001:
            continue
        msg = message_of(ev)
        if not msg:
            continue
        try:
            ctype = int(msg.get("content_type") or 0)
        except Exception:
            ctype = 0
        if ctype != 2021:
            continue
        content = content_of(msg)
        if not isinstance(content, dict):
            continue
        items = content.get("data")
        if not isinstance(items, list) or not items:
            items = [content]
        for item in items:
            if not isinstance(item, dict):
                continue
            url = item.get("video_url") or item.get("url") or ""
            if not url:
                url = _video_url_from_model(item.get("video_model"))
            if not url or not url.startswith("http"):
                continue
            if re.search(r"\.(png|jpe?g|webp|gif)(~|\?|$)", url):
                continue
            if not re.search(r"(\.mp4|\.m3u8|/video/|video)", url):
                continue
            if url in seen:
                continue
            seen.add(url)
            cover = item.get("cover_url") or ""
            if not cover and isinstance(item.get("cover"), dict):
                cover = item["cover"].get("url") or ""
            out.append({"url": url, "cover": cover})
    return out


def _video_url_from_model(raw: Any) -> str:
    vm = raw
    if isinstance(vm, str):
        vm = _json_maybe(vm)
    if not isinstance(vm, dict):
        return ""
    vlist = vm.get("video_list")
    if isinstance(vlist, dict):
        vlist = list(vlist.values())
    for info in (vlist or []):
        if not isinstance(info, dict):
            continue
        main = info.get("main_url") or ""
        if not main:
            continue
        pad = "=" * ((4 - len(main) % 4) % 4)
        try:
            decoded = base64.b64decode(main + pad).decode("utf-8")
        except Exception:
            decoded = ""
        if decoded.startswith("http"):
            return decoded
    return ""


def extract_task_id(frames: list[dict[str, Any]]) -> str:
    for ev in frames:
        if ev.get("event_type") != 2001:
            continue
        payload = event_payload(ev)
        if not payload:
            continue
        fin = payload.get("fin_reason")
        if isinstance(fin, dict):
            task = fin.get("async_task")
            if isinstance(task, dict) and task.get("id") and str(task["id"]) != "0":
                return str(task["id"])
        if payload.get("task_id") and str(payload["task_id"]) != "0":
            return str(payload["task_id"])
    return ""


def extract_conversation_id(raw: str, frames: list[dict[str, Any]] | None = None) -> str:
    """Find the conversation id in a new-protocol completion stream.

    The ack frame (the second one usually) carries
    {"ack_client_meta": {"conversation_id": "..."}}. Fall back to a regex over the
    raw text.
    """
    def walk(obj: Any) -> str:
        if isinstance(obj, dict):
            meta = obj.get("ack_client_meta")
            if isinstance(meta, dict):
                cid = meta.get("conversation_id")
                if cid and str(cid) != "0":
                    return str(cid)
            for v in obj.values():
                r = walk(v)
                if r:
                    return r
        elif isinstance(obj, list):
            for v in obj:
                r = walk(v)
                if r:
                    return r
        return ""

    for f in frames or []:
        r = walk(f)
        if r:
            return r
    m = re.search(r'"conversation_id"\s*:\s*"(\d{5,})"', raw or "")
    return m.group(1) if m else ""


def extract_ack_meta(raw: str, frames: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """Return ack_client_meta from a completion stream.

    It carries conversation_id, local_conversation_id and conversation_type.
    Used to archive the conversation after a media job is done.
    """
    def walk(obj: Any) -> dict[str, Any] | None:
        if isinstance(obj, dict):
            meta = obj.get("ack_client_meta")
            if isinstance(meta, dict) and meta.get("conversation_id"):
                return meta
            for v in obj.values():
                r = walk(v)
                if r:
                    return r
        elif isinstance(obj, list):
            for v in obj:
                r = walk(v)
                if r:
                    return r
        return None

    for f in frames or []:
        r = walk(f)
        if r:
            return r
    return {}


# ---- async video result: read it from the conversation message list ---------- #
def messagelist_query(session: Any) -> dict[str, str]:
    """Query params the web client uses for /alice/... (measured to work unsigned)."""
    dev = getattr(session, "device_id", "") or ("7" + "0" * 18)
    tea = getattr(session, "tea_uuid", "") or ("7" + "0" * 18)
    return {
        "aid": "497858", "device_id": dev, "device_platform": "web",
        "language": "zh", "pc_version": "3.50.4", "pkg_type": "release_version",
        "real_aid": "497858", "region": "CN", "samantha_web": "1", "sys_region": "CN",
        "tea_uuid": tea, "use-olympus-account": "1", "version_code": "20800",
        "web_id": tea,
    }


def _blocks_of_message(msg: dict[str, Any]) -> list[dict[str, Any]]:
    raw = msg.get("content")
    blocks = raw
    if isinstance(raw, str):
        try:
            blocks = json.loads(raw)
        except Exception:
            blocks = None
    if isinstance(blocks, dict):
        blocks = blocks.get("blocks") or [blocks]
    return [b for b in (blocks or []) if isinstance(b, dict)]


def video_from_messages(messages: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Find a finished video in a list of message objects (latest_messagelist).

    The ready message has a block with block_type 2074 and
    content = {"creations":[{"type":2,"video":{"download_url":...,"cover":{...}}}]}
    (content_v2 carries the same under creation_block.creations).
    """
    for msg in messages or []:
        if not isinstance(msg, dict):
            continue
        for block in _blocks_of_message(msg):
            cands: list[Any] = []
            for field in ("content", "content_v2"):
                raw = block.get(field)
                if isinstance(raw, str):
                    try:
                        raw = json.loads(raw)
                    except Exception:
                        raw = None
                if isinstance(raw, dict):
                    if isinstance(raw.get("creations"), list):
                        cands.extend(raw["creations"])
                    cb = raw.get("creation_block")
                    if isinstance(cb, dict) and isinstance(cb.get("creations"), list):
                        cands.extend(cb["creations"])
            for c in cands:
                if not isinstance(c, dict):
                    continue
                v = c.get("video")
                if not isinstance(v, dict):
                    continue
                url = (v.get("download_url") or v.get("play_url") or v.get("url") or "")
                url = str(url).replace("\\u0026", "&")
                if not url.startswith("http"):
                    continue
                cover = ""
                cov = v.get("cover")
                if isinstance(cov, dict):
                    for f in ("image_preview", "image_thumb"):
                        node = cov.get(f)
                        if isinstance(node, dict) and node.get("url"):
                            cover = str(node["url"])
                            break
                return {"url": url, "cover_url": cover,
                        "vid": v.get("vid", ""), "duration": v.get("duration")}
    return None


def message_text(msg: dict[str, Any]) -> str:
    """Visible text of a latest_messagelist message object."""
    out: list[str] = []
    for block in _blocks_of_message(msg):
        for field in ("content_v2", "content"):
            raw = block.get(field)
            if isinstance(raw, str):
                try:
                    raw = json.loads(raw)
                except Exception:
                    continue
            if isinstance(raw, dict):
                tb = raw.get("text_block")
                if isinstance(tb, dict) and isinstance(tb.get("text"), str):
                    out.append(tb["text"])
                    break
                t = raw.get("text")
                if isinstance(t, str) and t:
                    out.append(t)
                    break
    return "".join(out)


def latest_message_text(messages: list[dict[str, Any]]) -> str:
    """Text of the highest-index (newest) message."""
    if not messages:
        return ""
    newest = max((m for m in messages if isinstance(m, dict)),
                 key=lambda m: m.get("index") or 0, default=None)
    return message_text(newest) if newest else ""


def needs_confirmation(text: str) -> bool:
    """The video ability sometimes answers with a plan and asks to confirm first.

    Observed: "视频生成消耗较高，确认后将按所示方案开始后台生成。是否按以上参数
    开始生成视频？" and "确认后我再开始生成视频。" In that case the task has NOT been
    submitted; we must send a confirmation message in the same conversation.
    """
    t = text or ""
    if not t:
        return False
    return ("是否" in t or "确认后" in t) and (
        "开始生成" in t or "开始后台生成" in t or "生成视频" in t)


def is_acceptance(text: str) -> bool:
    return any(p in (text or "") for p in _ACCEPT_PHRASES)


def is_blocked_text(text: str) -> bool:
    return any(p in (text or "") for p in _BLOCK_PHRASES)


# --------------------------------------------------------------------------- #
# error detection
# --------------------------------------------------------------------------- #
def find_blocker(raw: str, frames: list[dict[str, Any]]) -> tuple[str, int, str] | None:
    """Classify an upstream refusal. Returns (kind, code, message) or None.

    kind is one of: not_logged_in, risk_control, quota, upstream.
    """
    text = raw or ""
    blob = text[:200000]
    low = blob.lower()

    if "登录已过期" in blob or "login invalid" in low or "710012001" in blob \
            or "710012000" in blob:
        return "not_logged_in", 710012001, "upstream says the session is expired"

    if "710022004" in blob or "shark_admin" in low or "verify_scene" in low:
        return "risk_control", 710022004, "upstream answered 710022004"
    if any(p in blob for p in _RATE_PHRASES) or "710022002" in blob:
        return "risk_control", 710022002, "upstream says 当前服务访问频繁 (710022002)"
    if "免费次数已用完" in blob or "额度已用尽" in blob or "开通豆包专业版" in blob \
            or "今日额度" in blob:
        return "quota", 0, "upstream says the daily quota is exhausted"

    for ev in frames:
        if ev.get("event_type") != 2005:
            continue
        payload = event_payload(ev) or {}
        code = payload.get("code")
        msg = str(payload.get("message") or payload.get("msg") or "")
        try:
            code_i = int(code) if code is not None else 0
        except Exception:
            code_i = 0
        if code_i in (710022002, 710022004, 710022001):
            return "risk_control", code_i, msg or "upstream refused (event 2005)"
        if code_i or msg:
            return "upstream", code_i, msg or ("upstream error code %s" % code)
    return None
