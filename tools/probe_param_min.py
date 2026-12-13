"""Which query parameters does /chat/completion actually require?

Measured: the full desktop set gives 710022004 (heavy risk control), a minimal set
gives 710022002, and NO query parameters at all returns content normally.

So the generation endpoint wants almost nothing. Find the exact minimum by removing
one parameter at a time from the working baseline.

    python tools/probe_param_min.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

from doubao_client import im_protocol as im  # noqa: E402
from doubao_client.client import DoubaoClient  # noqa: E402
from doubao_client.session import Session  # noqa: E402

BASE_URL = "https://www.doubao.com/chat/completion"
CANDIDATES = {
    "device_platform": "web",
    "language": "zh",
    "region": "cn",
}


def probe(client: DoubaoClient, label: str, params: dict[str, str]) -> str:
    body = im.chat_body("hi")
    try:
        r = client.http.post(BASE_URL, json=body, params=params or None,
                             stream=True, timeout=60)
    except Exception as e:
        return "EXC " + str(e)[:40]

    # read a few frames; the content arrives after the ack/meta frames
    seen = []
    blocks = 0
    try:
        for i, frame in enumerate(im.iter_frames(r)):
            text = json.dumps(frame, ensure_ascii=False)
            seen.append(text)
            if "text_block" in text:
                blocks += 1
            if i >= 4:
                break
    except Exception as e:
        return "READ_ERR " + str(e)[:30]
    finally:
        try:
            r.close()
        except Exception:
            pass

    joined = "\n".join(seen)
    for code in ("710022004", "710022002", "710020202"):
        if code in joined:
            return code
    if blocks:
        return "OK"
    return ("(no content, %d frames) " % len(seen)) + (joined[:36] or "")


def main() -> int:
    client = DoubaoClient(Session.load())

    cases: list[tuple[str, dict[str, str]]] = [("no params", {})]
    cases.append(("all three", dict(CANDIDATES)))
    for key in CANDIDATES:
        cases.append(("only " + key, {key: CANDIDATES[key]}))
        cases.append(("without " + key,
                      {k: v for k, v in CANDIDATES.items() if k != key}))

    print("%-26s %-10s %s" % ("case", "verdict", "params"))
    for label, params in cases:
        verdict = probe(client, label, params)
        print("%-26s %-10s %s" % (label, verdict, json.dumps(params) or "{}"))
        if verdict.startswith("EXC"):
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
