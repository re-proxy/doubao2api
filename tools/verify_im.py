"""Live verification of the real protocol: multi-turn, reasoning, OpenAI layer.

    python tools/verify_im.py            # all three
    python tools/verify_im.py --turn     # just multi-turn
"""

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
from doubao_client.client import DoubaoClient, DoubaoError  # noqa: E402
from doubao_client.session import Session  # noqa: E402

GAP = 4.0


def check_multi_turn(cli: DoubaoClient) -> dict:
    """One conversation, two turns, second turn must recall the first."""
    out: dict = {}
    r1 = cli.chat("我叫小明，请记住我的名字。只回复\"好的\"")
    out["turn1_text"] = r1.text[:60]
    out["conversation_id"] = r1.conversation_id
    if not r1.conversation_id or r1.conversation_id == "0":
        out["ok"] = False
        out["reason"] = "no conversation_id"
        return out
    time.sleep(GAP)
    r2 = cli.chat("我叫什么名字？", conversation_id=r1.conversation_id)
    out["turn2_text"] = r2.text[:120]
    out["ok"] = "小明" in r2.text
    return out


def check_reasoning(cli: DoubaoClient) -> dict:
    blocks: dict[int, int] = {}
    text = ""
    for delta in cli.chat_stream("9.11 和 9.9 哪个大？请先仔细思考再回答。",
                                 need_deep_think=1):
        for bt in delta.block_types:
            blocks[bt] = blocks.get(bt, 0) + 1
        text += delta.text
    return {"ok": any(bt != 10000 for bt in blocks), "blocks": blocks,
            "text": text[:160]}


def check_openai() -> dict:
    httpd = server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    httpd.daemon_threads = True
    port = httpd.server_address[1]
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    body = json.dumps({"model": "doubao",
                       "messages": [{"role": "user", "content": "用一句话说明什么是SSE"}]}).encode()
    req = urllib.request.Request("http://127.0.0.1:%d/v1/chat/completions" % port,
                                 data=body, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=180) as r:
            data = json.loads(r.read())
        msg = data["choices"][0]["message"]
        return {"ok": bool(msg.get("content")), "chars": len(msg.get("content") or ""),
                "conversation_id": data.get("conversation_id")}
    finally:
        httpd.shutdown()
        httpd.server_close()


def main() -> int:
    only = sys.argv[1] if len(sys.argv) > 1 else ""
    cli = DoubaoClient(Session.load())
    results: dict = {}

    if only in ("", "--turn"):
        print("[1] multi-turn ...", flush=True)
        try:
            results["multi_turn"] = check_multi_turn(cli)
            print("   ", json.dumps(results["multi_turn"], ensure_ascii=False)[:300])
        except DoubaoError as e:
            results["multi_turn"] = {"ok": False, "error": "%s: %s" % (e.kind, e)}
            print("    ERROR", e.kind, str(e)[:200])

    if only in ("", "--think"):
        time.sleep(GAP)
        print("[2] reasoning ...", flush=True)
        try:
            results["reasoning"] = check_reasoning(cli)
            print("   ", json.dumps(results["reasoning"], ensure_ascii=False)[:300])
        except DoubaoError as e:
            results["reasoning"] = {"ok": False, "error": "%s: %s" % (e.kind, e)}
            print("    ERROR", e.kind, str(e)[:200])

    if only in ("", "--openai"):
        time.sleep(GAP)
        print("[3] openai layer ...", flush=True)
        try:
            results["openai"] = check_openai()
            print("   ", json.dumps(results["openai"], ensure_ascii=False)[:300])
        except Exception as e:
            results["openai"] = {"ok": False, "error": str(e)[:200]}
            print("    ERROR", str(e)[:200])

    cli.close()
    print("\nsummary:", {k: bool(v.get("ok")) for k, v in results.items()})
    return 0 if all(v.get("ok") for v in results.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
