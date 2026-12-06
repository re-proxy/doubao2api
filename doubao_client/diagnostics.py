"""
端到端可观测性：把每一步的结果都记下来，而不是靠猜。

这个模块提供：
  * `trace()` - 一次请求的完整记录（cookie 状态、csrf、签名、请求、响应）
  * `write_report()` - 落盘成 jsonl，便于事后比对

设计原则（来自踩过的坑）：
  服务端对不同失败原因返回不同的 code，但有些 code 会掩盖真正原因 ——
  例如 1003 对「格式错误」和「号码不存在」返回一样，16 对「路径错」和
  「aid 不对」返回一样。所以必须**记录链路**，而不是只看最后一个 code。
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_LOG = ROOT / "logs" / "requests.jsonl"


@dataclass
class Step:
    name: str
    ok: bool = False
    detail: str = ""
    data: dict[str, Any] = field(default_factory=dict)
    error: str = ""


class Trace:
    """Collects steps, then emits them together."""

    def __init__(self, label: str = "") -> None:
        self.label = label
        self.steps: list[Step] = []
        self.started = time.time()

    def step(self, name: str, ok: bool, detail: str = "",
             **data: Any) -> Step:
        s = Step(name=name, ok=ok, detail=detail, data=data)
        self.steps.append(s)
        mark = "ok  " if ok else "FAIL"
        print("  [%s] %-22s %s" % (mark, name, detail))
        for k, v in data.items():
            text = str(v)
            if len(text) > 120:
                text = text[:120] + "…"
            print("         %-18s %s" % (k, text))
        return s

    def fail(self, name: str, error: Any, **data: Any) -> Step:
        s = self.step(name, False, str(error)[:200], **data)
        s.error = repr(error)
        return s

    @property
    def ok(self) -> bool:
        return all(s.ok for s in self.steps)

    def first_failure(self) -> Step | None:
        return next((s for s in self.steps if not s.ok), None)

    def as_dict(self) -> dict[str, Any]:
        return {
            "label": self.label,
            "ok": self.ok,
            "elapsed_s": round(time.time() - self.started, 2),
            "steps": [
                {"name": s.name, "ok": s.ok, "detail": s.detail,
                 "data": s.data, "error": s.error}
                for s in self.steps
            ],
            "first_failure": (self.first_failure().name
                              if not self.ok else None),
        }

    def write(self, path: Path | None = None) -> Path:
        target = Path(path) if path else DEFAULT_LOG
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(self.as_dict(), ensure_ascii=False) + "\n")
        return target


def redact(value: str, keep: int = 6) -> str:
    """Never print a whole cookie or token."""
    value = str(value or "")
    if len(value) <= keep * 2:
        return value
    return value[:keep] + "…(%d)" % len(value)


def guard(trace: Trace, name: str,
          fn: Callable[[], Any]) -> Any:
    """Run fn, recording it as a step; exceptions become failures, not crashes."""
    try:
        out = fn()
        trace.step(name, True)
        return out
    except Exception as e:
        trace.fail(name, e)
        return None
