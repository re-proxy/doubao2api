"""The country table shipped with the client, for the login form.

`countries.json` is extracted from the client bundle by
`tools/extract_countries.py`: 212 entries of
`{iso, code (dial prefix), cn, en, py (pinyin)}`.

The client's own selector is a searchable dropdown over this list (pinyin,
English or Chinese), remembers the last choice, and defaults to +86 — this module
exposes the same data to the page.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).resolve().parent / "countries.json"
DEFAULT_ISO = "CN"
DEFAULT_CODE = "86"


@lru_cache(maxsize=1)
def all_countries() -> list[dict[str, str]]:
    try:
        rows = json.loads(DATA.read_text(encoding="utf-8"))
    except Exception:
        return [{"iso": "CN", "code": "86", "cn": "中国", "en": "China", "py": "zhongguo"}]
    return [r for r in rows if isinstance(r, dict) and r.get("code")]


def dial_code(iso: str) -> str:
    """Dial prefix for an ISO country code, or "" if unknown."""
    iso = (iso or "").upper()
    for row in all_countries():
        if row["iso"] == iso:
            return row["code"]
    return ""


def by_code(code: str) -> dict[str, str] | None:
    code = (code or "").lstrip("+")
    for row in all_countries():
        if row["code"] == code:
            return row
    return None


def compact() -> list[list[str]]:
    """[[iso, dial, cn, en, pinyin]] — small payload for the page."""
    return [[r["iso"], r["code"], r["cn"], r["en"], r.get("py", "")]
            for r in all_countries()]
