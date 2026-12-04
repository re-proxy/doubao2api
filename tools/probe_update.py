"""Find the official channel that publishes the current client version.

We need this because the signature SDK is a *versioned asset*: if ByteDance
rotates webmssdk, a pinned copy silently stops signing and the API dies. So the
build (or a cron) should ask the official endpoint "what is the latest client?"
rather than trusting a hard-coded 2.37.18.

Probes candidate URLs, looks for `doubao_pc/<version>/` and `win_x64_url`.

    python tools/probe_update.py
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

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/147.0.0.0 Safari/537.36")

CANDIDATES = [
    "https://www.doubao.com/download",
    "https://www.doubao.com/chat/download",
    "https://www.doubao.com/api/download/latest",
    "https://www.doubao.com/api/client/version",
    "https://lf-flow-web-cdn.doubao.com/obj/flow-doubao/doubao_pc/latest.json",
]

VER = re.compile(r"doubao_pc/(\d+\.\d+\.\d+)/")
URL = re.compile(r"https://[^\s\"'\\]{20,200}?Doubao_installer[^\s\"'\\]{0,60}\.exe")


def main() -> int:
    s = requests.Session()
    s.headers.update({"User-Agent": UA, "Accept": "*/*"})
    for url in CANDIDATES:
        try:
            r = s.get(url, timeout=25, allow_redirects=True)
        except Exception as e:
            print("%-62s EXC %s" % (url, e))
            continue
        body = r.text if "json" in (r.headers.get("content-type") or "") else r.text
        vers = sorted(set(VER.findall(body)))
        urls = sorted(set(URL.findall(body)))
        print("%-62s %s %8d B  versions=%s urls=%d"
              % (url, r.status_code, len(r.content), vers[:4] or "-", len(urls)))
        for u in urls[:2]:
            print("      ->", u[:150])
        if not vers and not urls and r.status_code == 200:
            for key in ("win_x64_url", "latest_version", "version"):
                i = body.find(key)
                if i >= 0:
                    print("      %s: %s" % (key, body[max(0, i - 60):i + 160].replace("\n", " ")[:200]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
