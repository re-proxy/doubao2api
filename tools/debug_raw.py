"""Dump the raw SSE bytes of a live call (no decoding helpers in the way)."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

from doubao_client.client import DoubaoClient
from doubao_client import params, protocol
from doubao_client.session import Session

cli = DoubaoClient(Session.load())
body = protocol.chat_body(sys.argv[1] if len(sys.argv) > 1 else "用一句话介绍你自己")
raw = json.dumps(body, ensure_ascii=False)
url, headers = cli._signed(params.CHAT_PATH, raw)
print("POST", url[:160], "...")
resp = cli.http.post(url, data=raw.encode("utf-8"), headers=headers, timeout=120, stream=True)
print("status", resp.status_code, resp.headers.get("content-type"), "encoding-guess:", resp.encoding)
print("encoding header:", resp.headers.get("content-encoding"))
chunks = []
n = 0
for chunk in resp.iter_content(chunk_size=1):
    chunks.append(chunk)
    if sum(len(c) for c in chunks) > 3000 or chunk == b"\n" and sum(len(c) for c in chunks) > 800:
        break
blob = b"".join(chunks)
print("raw bytes:", len(blob))
print(blob[:1200].decode("utf-8", "replace"))
print("---")
print(blob[:1200].decode("latin-1", "replace")[:300])
cli.close()
