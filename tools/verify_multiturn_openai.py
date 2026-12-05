"""Multi-turn through the OpenAI-compatible layer (the way users will call it)."""

from __future__ import annotations

import json
import sys
import threading
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

from doubao_client import server  # noqa: E402


def post(port: int, payload: dict, timeout: float = 180.0) -> dict:
    req = urllib.request.Request(
        "http://127.0.0.1:%d/v1/chat/completions" % port,
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace")
        print("  HTTP %s: %s" % (e.code, body[:400]))
        raise


def main() -> int:
    # Being rate-limited while testing says nothing about the feature; slow the
    # client down so the two turns can never be mistaken for a burst.
    server.get_client().min_interval = 8.0

    httpd = server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    httpd.daemon_threads = True
    port = httpd.server_address[1]
    threading.Thread(target=httpd.serve_forever, daemon=True).start()

    r1 = post(port, {"model": "doubao",
                     "messages": [{"role": "user",
                                   "content": "犬夜叉的主角叫什么名字？只回答名字。"}]})
    conv = r1.get("conversation_id") or ""
    a1 = r1["choices"][0]["message"]["content"]
    print("turn1:", a1[:50], "| conv:", conv)

    time.sleep(12)
    r2 = post(port, {"model": "doubao", "conversation_id": conv,
                     "messages": [{"role": "user",
                                   "content": "那他的哥哥叫什么名字？只回答名字。"}]})
    a2 = r2["choices"][0]["message"]["content"]
    print("turn2:", a2[:80])

    ok = "杀生丸" in a2
    print("\nmulti-turn recall:", ok)
    httpd.shutdown()
    httpd.server_close()
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
