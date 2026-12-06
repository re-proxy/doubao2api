"""Replay the user's exported cURL verbatim.

If this returns data, the cookie/session is fine and our hand-built chat request
is what differs. If it fails, the exported session is already stale.

Runs the command exactly as exported (only stripping cmd escaping), so nothing
about how *we* build requests can influence the outcome.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

CURL = Path(r"F:\Doubao_sandbox\url.txt")


def normalise(text: str) -> str:
    """Turn a Windows 'Copy as cURL (cmd)' into something bash-like."""
    text = text.replace("\r\n", "\n")
    text = re.sub(r"\^(.)", r"\1", text)          # undo cmd escaping
    text = text.replace("^", "")                  # any leftovers
    text = re.sub(r'\\\n', " ", text)             # join line continuations
    text = text.replace("curl.exe", "curl")
    return text.strip()


def main() -> int:
    import shlex

    raw = CURL.read_text(encoding="utf-8", errors="replace")
    cmd = normalise(raw)
    print("command length:", len(cmd))
    head = re.sub(r"(cookie:\s*)([^\"']{40})[^\"']*", r"\1\2…", cmd, flags=re.I)
    print("preview:", head[:200], "\n")

    # Do NOT let a shell parse this: the URL is full of '&', which cmd treats as a
    # command separator (that is what produced "Port number was not a decimal").
    parts = shlex.split(cmd, posix=True)
    if parts and parts[0].lower() in ("curl.exe", "curl"):
        parts = parts[1:]
    try:
        res = subprocess.run(["curl"] + parts, capture_output=True, timeout=60)
    except FileNotFoundError:
        print("curl not found on PATH; falling back to requests")
        return replay_with_requests(cmd)
    except subprocess.TimeoutExpired:
        print("TIMEOUT")
        return 1

    out = res.stdout.decode("utf-8", "replace")
    err = res.stderr.decode("utf-8", "replace")
    print("exit:", res.returncode, "| stdout:", len(out), "bytes")
    if err.strip():
        print("stderr:", err.strip()[:300])
    print("body:", out[:900] if out else "(empty)")
    return 0


def replay_with_requests(cmd: str) -> int:
    """Same thing without a curl binary: parse the command and use requests."""
    import shlex

    import requests

    parts = shlex.split(cmd, posix=True)
    url = next((p for p in parts if p.startswith("http")), "")
    headers: dict[str, str] = {}
    for i, part in enumerate(parts):
        if part in ("-H", "--header") and i + 1 < len(parts):
            kv = parts[i + 1]
            if ":" in kv:
                k, v = kv.split(":", 1)
                headers[k.strip()] = v.strip()
    data = None
    for flag in ("--data-raw", "--data", "-d"):
        if flag in parts:
            idx = parts.index(flag)
            if idx + 1 < len(parts):
                data = parts[idx + 1]
                break
    method = "POST" if data else "GET"
    print("method:", method, "| url:", url[:110])
    r = requests.request(method, url, headers=headers,
                         data=data.encode() if data else None, timeout=60)
    print("status:", r.status_code)
    print("body:", (r.text or "")[:900])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
