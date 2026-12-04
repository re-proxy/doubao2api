"""Discover the API the official download page uses to resolve the client URL.

The page is a SPA, so `win_x64_url` never appears in the HTML. This walks the
page's script chunks, finds the one that mentions `win_x64_url`, and prints the
API path it calls next to it.

    python tools/discover_update_api.py
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

import requests  # noqa: E402

PAGE = "https://www.doubao.com/download"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/147.0.0.0 Safari/537.36")
SCRIPT = re.compile(r'src="(https://[^"]+?\.js)"')
API_PATH = re.compile(r'["\'](/(?:api|alice|samantha|passport)?/?[a-z0-9_\-/]{4,60})["\']')
MAX_CHUNKS = 40
MAX_BYTES = 6_000_000


def main() -> int:
    s = requests.Session()
    s.headers.update({"User-Agent": UA})
    r = s.get(PAGE, timeout=30)
    print("page:", r.status_code, len(r.content), "bytes")
    srcs = list(dict.fromkeys(SCRIPT.findall(r.text)))
    print("script chunks:", len(srcs))

    hits = 0
    for src in srcs[:MAX_CHUNKS]:
        try:
            c = s.get(src, timeout=30)
        except Exception:
            continue
        if len(c.content) > MAX_BYTES:
            continue
        body = c.text
        if "win_x64_url" not in body:
            continue
        hits += 1
        print("\n=== %s (%d bytes)" % (src.rsplit("/", 1)[-1], len(c.content)))
        for m in re.finditer(r"win_x64_url", body):
            i = m.start()
            window = body[max(0, i - 1200): i + 400]
            paths = sorted(set(API_PATH.findall(window)))
            interesting = [p for p in paths
                           if any(k in p for k in ("download", "version", "update", "client", "pack"))]
            if interesting:
                print("   near win_x64_url:", interesting[:8])
        # the fetch call itself
        for m in re.finditer(r'(?:get|post)\(["\']([^"\']{6,80})["\']', body):
            p = m.group(1)
            if any(k in p for k in ("download", "version", "update")):
                print("   request:", p)
        if hits >= 3:
            break

    if not hits:
        print("\nno chunk mentions win_x64_url; the URL is likely server-rendered "
              "per request or built from a template")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
