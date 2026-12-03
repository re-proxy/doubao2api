"""End-to-end check: run the OpenAI layer in-process against the real upstream.

No mocks here: this starts ThreadingHTTPServer on a free port, then talks to it
with plain urllib exactly like an OpenAI client would, and prints what came back.

    python tools/e2e_check.py [--model doubao] [--prompt "..."]
"""

from __future__ import annotations

import argparse
import json
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

from doubao_client import server  # noqa: E402


def post(port: int, payload: dict, timeout: float = 180.0):
    req = urllib.request.Request(
        "http://127.0.0.1:%d/v1/chat/completions" % port,
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
    )
    return urllib.request.urlopen(req, timeout=timeout)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="doubao")
    ap.add_argument("--prompt", default="用一句话说明什么是HTTP流式传输")
    ap.add_argument("--stream", action="store_true", help="also exercise the streaming path")
    args = ap.parse_args()

    httpd = server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    httpd.daemon_threads = True
    port = httpd.server_address[1]
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    print("server on 127.0.0.1:%d" % port)

    with urllib.request.urlopen("http://127.0.0.1:%d/health" % port, timeout=10) as r:
        print("health:", json.loads(r.read()))

    t0 = time.time()
    with post(port, {"model": args.model,
                     "messages": [{"role": "user", "content": args.prompt}]}) as r:
        data = json.loads(r.read())
    dt = time.time() - t0
    msg = data["choices"][0]["message"]
    print("\n[non-stream] %.1fs  finish=%s" % (dt, data["choices"][0]["finish_reason"]))
    print("content  :", (msg.get("content") or "")[:600])
    if msg.get("reasoning_content"):
        print("thinking :", msg["reasoning_content"][:600])
    print("conv_id  :", repr(data.get("conversation_id")))

    if args.stream:
        t0 = time.time()
        print("\n[stream]")
        with post(port, {"model": args.model, "stream": True,
                         "messages": [{"role": "user", "content": args.prompt}]}) as r:
            think = text = ""
            n = 0
            for raw in r:
                line = raw.decode("utf-8", "replace").strip()
                if not line.startswith("data: "):
                    continue
                body = line[6:]
                if body == "[DONE]":
                    break
                chunk = json.loads(body)
                if "error" in chunk:
                    print("ERROR chunk:", chunk["error"])
                    break
                delta = chunk["choices"][0]["delta"]
                think += delta.get("reasoning_content", "")
                text += delta.get("content", "")
                n += 1
        print("chunks   : %d  in %.1fs" % (n, time.time() - t0))
        print("text     :", text[:600])
        if think:
            print("thinking :", think[:400])

    httpd.shutdown()
    httpd.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
