"""Find the aid the doubao.com web login page initialises passport with.

The passport SDK gets `aid` from its constructor, which the web page supplies. The
desktop bundle hard-codes 497858; the web page may use a different value, and that
is the one the x8/r8 routes accept.

Approach: fetch the login page and its script chunks, then look for
`aid` assignments and passport jssdk initialisation.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import requests

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "reference" / "web_aid_findings.json"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/147.0.0.0 Safari/537.36")

PAGES = [
    "https://www.doubao.com/chat/",
    "https://www.doubao.com/login",
    "https://www.doubao.com/passport/login",
]

# aid assignments and passport init calls
AID_PATTERNS = [
    re.compile(r'aid\s*[:=]\s*["\']?(\d{3,10})'),
    re.compile(r'"aid"\s*:\s*["\']?(\d{3,10})'),
    re.compile(r'\\"aid\\"\s*:\s*\\?"?(\d{3,10})'),
    re.compile(r'appId\s*[:=]\s*["\']?(\d{3,10})'),
    re.compile(r'passport[_A-Za-z]*aid["\']?\s*[:=]\s*["\']?(\d{3,10})', re.I),
]
SCRIPT = re.compile(r'src="(https://[^"]+?\.js)"')


def scan(text: str) -> dict[str, int]:
    found: dict[str, int] = {}
    for rx in AID_PATTERNS:
        for m in rx.finditer(text):
            value = m.group(1)
            found[value] = found.get(value, 0) + 1
    return found


def main() -> int:
    s = requests.Session()
    s.headers.update({"User-Agent": UA, "Accept-Language": "zh-CN,zh;q=0.9"})
    results: dict[str, dict] = {}

    for page in PAGES:
        try:
            r = s.get(page, timeout=30)
        except Exception as e:
            print("%-44s EXC %s" % (page, e))
            continue
        hits = scan(r.text)
        scripts = list(dict.fromkeys(SCRIPT.findall(r.text)))
        print("%-44s %s  %d bytes  aids=%s  scripts=%d"
              % (page, r.status_code, len(r.content),
                 sorted(hits.items(), key=lambda kv: -kv[1])[:5], len(scripts)))
        results[page] = {"status": r.status_code, "aids": hits, "scripts": len(scripts)}

        # scan a handful of chunks for passport init with an inline aid
        for src in scripts[:25]:
            if not re.search(r"passport|account|login", src, re.I):
                continue
            try:
                c = s.get(src, timeout=25)
            except Exception:
                continue
            if "passport" not in c.text and "aid" not in c.text:
                continue
            chunk_hits = scan(c.text)
            interesting = {k: v for k, v in chunk_hits.items()
                           if k != "497858" and len(k) >= 4}
            if interesting:
                print("    chunk %s -> %s"
                      % (src.rsplit("/", 1)[-1][:40],
                         sorted(interesting.items(), key=lambda kv: -kv[1])[:5]))
                results.setdefault("chunks", {})[src] = interesting

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
    print("\nwritten:", OUT)

    # the values that appear most often overall
    totals: dict[str, int] = {}
    for entry in results.values():
        if isinstance(entry, dict):
            for k, v in (entry.get("aids") or {}).items():
                totals[k] = totals.get(k, 0) + v
    if totals:
        print("\nmost frequent aid-like values:")
        for value, count in sorted(totals.items(), key=lambda kv: -kv[1])[:10]:
            print("   %-10s x%d" % (value, count))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
