"""The IM channel answers OK while /chat/completion is throttled. Can IM generate?

Two facts:
    /im/message/send_rate_limit  -> status_code 0, is_limit false
    /chat/completion             -> 710022002 当前服务访问频繁

So the IM transport is open. The question is whether message sending lives there
too. Look for the send command: the bundle's /im/* route list was extracted earlier
(tools/probe_im_paths.py). Find the one whose name means "send message" and ask it
what uplink key it expects.

    python tools/probe_im_generate.py
"""

from __future__ import annotations

import json
import re
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

import requests  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
BIZPAK = Path(r"F:\Doubao_sandbox\recon\bizpak")
BASE = "https://www.doubao.com"
JAR_FILE = ROOT / ".browser_jar.txt"

PARAMS = {"version_code": "20800", "language": "zh", "device_platform": "web",
          "aid": "497858", "real_aid": "497858"}
HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/147.0.0.0 Safari/537.36"),
    "Content-Type": "application/json; encoding=utf-8",
    "Accept": "*/*",
    "Referer": BASE + "/chat/",
    "Origin": BASE,
}

# commands worth trying, found by name
INTERESTING = ("send", "message", "completion", "chat", "reply", "conversation")


def find_im_paths() -> list[tuple[str, int]]:
    """Extract /im/* paths and their cmd numbers from the bundle."""
    found: dict[str, int] = {}
    cmd_of: dict[str, int] = {}
    for f in sorted(BIZPAK.glob("*.js")):
        try:
            text = f.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        for m in re.finditer(r'"(/im/[a-zA-Z0-9_/\-]{3,60})"', text):
            path = m.group(1)
            if not any(k in path for k in INTERESTING):
                continue
            # look nearby for a cmd number
            window = text[max(0, m.start() - 400): m.start() + 400]
            nums = re.findall(r"\b(2[0-9]{3})\b", window)
            if nums:
                cmd_of[path] = int(nums[0])
            found[path] = found.get(path, 0) + 1
    return [(p, cmd_of.get(p, 0)) for p in sorted(found)]


def load_jar() -> dict[str, str]:
    if JAR_FILE.exists():
        raw = JAR_FILE.read_text(encoding="utf-8").strip()
        return dict(p.split("=", 1) for p in raw.split(";") if "=" in p)
    return {}


def call(path: str, cmd: int, jar: dict) -> str:
    body = {"cmd": cmd, "uplink_body": {}, "sequence_id": str(uuid.uuid4()),
            "channel": 2, "version": "1"}
    # the uplink key must match the command; guess from the path
    key = path.strip("/").replace("/", "_").replace("-", "_") + "_uplink_body"
    body["uplink_body"] = {key: {}}
    try:
        r = requests.post(BASE + path, params=PARAMS, json=body, headers=HEADERS,
                          cookies=jar, timeout=25)
    except Exception as e:
        return "EXC " + str(e)[:40]
    text = (r.text or "").replace("\n", " ")
    try:
        d = r.json()
        return "%s %s" % (d.get("status_code"), str(d.get("status_desc"))[:30])
    except Exception:
        return text[:60]


def main() -> int:
    jar = load_jar()
    print("jar: %d cookies, user_token=%s\n" % (len(jar), "user_token" in jar))

    print("=== 从 bundle 找出的 /im/* 生成相关路径 ===")
    paths = find_im_paths()
    for p, cmd in paths[:30]:
        print("  cmd=%-6s %s" % (cmd or "?", p))

    if not paths:
        print("  没找到")
        return 1

    print("\n=== 逐个探测（用空 uplink，看它要什么）===")
    for p, cmd in paths[:12]:
        print("  %-46s -> %s" % (p, call(p, cmd or 0, jar)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
