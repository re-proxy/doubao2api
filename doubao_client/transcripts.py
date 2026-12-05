"""Persist conversation transcripts across restarts.

The upstream does not remember turns for us (verified), so the server replays the
history it holds. Keeping that only in memory means a restart silently loses every
conversation — bad for a long-running container.

Storage: one JSON file in the data dir, added to `.gitignore`, holding
``{conversation_id: [[role, text], ...]}``. No credentials, only chat text.
"""

from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path
from typing import Iterable

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_PATH = Path(os.environ.get("DOUBAO_CONV_FILE") or (ROOT / "conversations.json"))
MAX_TURNS = int(os.environ.get("DOUBAO_CONV_MAX_TURNS", "20"))
MAX_CONVERSATIONS = int(os.environ.get("DOUBAO_CONV_MAX", "200"))


class TranscriptStore:
    """Bounded, file-backed per-conversation history."""

    def __init__(self, path: Path | None = None, *, max_turns: int = MAX_TURNS,
                 max_conversations: int = MAX_CONVERSATIONS) -> None:
        self.path = Path(path) if path else DEFAULT_PATH
        self.max_turns = max(1, max_turns)
        self.max_conversations = max(1, max_conversations)
        self._lock = threading.RLock()
        self._data: dict[str, list[list[str]]] = {}
        self._loaded = False

    # -- io ---------------------------------------------------------------- #
    def load(self) -> "TranscriptStore":
        with self._lock:
            if self._loaded:
                return self
            self._loaded = True
            try:
                raw = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    for conv, turns in raw.items():
                        if isinstance(turns, list):
                            clean = [t for t in turns
                                     if isinstance(t, (list, tuple)) and len(t) == 2
                                     and all(isinstance(x, str) for x in t)]
                            if clean:
                                self._data[str(conv)] = [list(t) for t in clean]
            except FileNotFoundError:
                pass
            except Exception:
                # a corrupt file must never take the service down
                self._data = {}
            return self

    def save(self) -> None:
        with self._lock:
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                tmp = self.path.with_suffix(".json.tmp")
                tmp.write_text(json.dumps(self._data, ensure_ascii=False),
                               encoding="utf-8")
                tmp.replace(self.path)
            except Exception:
                pass

    # -- api --------------------------------------------------------------- #
    def history(self, conversation_id: str) -> list[tuple[str, str]]:
        if not conversation_id:
            return []
        with self._lock:
            self.load()
            return [(r, t) for r, t in self._data.get(conversation_id, [])]

    def append(self, conversation_id: str, role: str, text: str,
               *, flush: bool = True) -> None:
        if not conversation_id or not text:
            return
        with self._lock:
            self.load()
            turns = self._data.setdefault(conversation_id, [])
            turns.append([role, text])
            keep = self.max_turns * 2
            if len(turns) > keep:
                del turns[: len(turns) - keep]
            self._trim_conversations()
            if flush:
                self.save()

    def forget(self, conversation_id: str) -> bool:
        with self._lock:
            self.load()
            removed = self._data.pop(conversation_id, None) is not None
            if removed:
                self.save()
            return removed

    def stats(self) -> dict[str, int]:
        with self._lock:
            self.load()
            return {"conversations": len(self._data),
                    "turns": sum(len(v) for v in self._data.values())}

    # -- internals --------------------------------------------------------- #
    def _trim_conversations(self) -> None:
        over = len(self._data) - self.max_conversations
        if over <= 0:
            return
        # oldest-first: dicts keep insertion order, and re-inserting keeps it fresh
        for conv in list(self._data)[:over]:
            self._data.pop(conv, None)


# Process-wide store used by the HTTP layer.
STORE = TranscriptStore()


def history_for(conversation_id: str) -> list[tuple[str, str]]:
    return STORE.history(conversation_id)


def remember(conversation_id: str, role: str, text: str) -> None:
    STORE.append(conversation_id, role, text)
