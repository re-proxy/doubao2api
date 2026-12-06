"""Show the exact uplink_body the working cURL used.

`/im/project/list` succeeded, so its body is the reference shape. Our hand-built
envelope gets 712012002 不支持编码类型, which means we are not sending what the
server expects — compare, do not guess.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

CURL = Path(r"F:\Doubao_sandbox\url.txt")
text = re.sub(r"\^(.)", r"\1", CURL.read_text(encoding="utf-8", errors="replace"))
text = text.replace("\\\r\n", " ").replace("\\\n", " ").replace('\\"', '"')

m = re.search(r"(?:--data-raw|--data|-d)\s+'([^']*)'", text, re.S)
if not m:
    m = re.search(r'(?:--data-raw|--data|-d)\s+"([^"]*)"', text, re.S)
if not m:
    print("no data flag found")
    raise SystemExit(1)

raw = m.group(1).replace('^"', '"').replace("^", "")
print("body length:", len(raw))
try:
    obj = json.loads(raw)
except Exception as e:
    print("not valid json:", e)
    print(raw[:600])
    raise SystemExit(1)

print("top-level keys:", sorted(obj))
print(json.dumps(obj, ensure_ascii=False, indent=2)[:1200])
