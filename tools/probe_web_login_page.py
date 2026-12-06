"""Try the exact request the web page would make, by reading its own code.

The web login page also uses aid 497858, so the aid is not the differentiator.
Something else in the request is.

The page loads /login; its chunks contain the passport init. Find:
  * the passport SDK version the page uses (passport_jssdk_version)
  * how it shapes the send-code call
  * whether it uses a different host or prefix

Then compare against what we send.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import requests

ROOT = Path(__file__).resolve().parent.parent
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/147.0.0.0 Safari/537.36")

INTERESTING = [
    (r'passport_jssdk_version["\']?\s*[:=]\s*["\']([\d.]+)', "jssdk_version"),
    (r'passport_jssdk_type["\']?\s*[:=]\s*["\'](\w+)', "jssdk_type"),
    (r'is_from_ttaccountsdk["\']?\s*[:=]\s*["\']?(\d)', "is_from_ttaccountsdk"),
    (r'(/passport[a-z0-9_/\-]{4,60})', "passport_path"),
    (r'sdk_version["\']?\s*[:=]\s*["\']([\w.\-]+)', "sdk_version"),
    (r'account_sdk_source["\']?\s*[:=]\s*["\'](\w+)', "account_sdk_source"),
]


def chunks_from(url: str, s: requests.Session) -> list[str]:
    r = s.get(url, timeout=30)
    srcs = re.findall(r'src="(https://[^"]+?\.js)"', r.text)
    # also look for inline script that assigns a chunk manifest
    return list(dict.fromkeys(srcs))


def main() -> int:
    s = requests.Session()
    s.headers.update({"User-Agent": UA, "Accept-Language": "zh-CN,zh;q=0.9"})

    page = "https://www.doubao.com/login"
    r = s.get(page, timeout=30)
    print("page:", page, r.status_code, len(r.content), "bytes")

    srcs = chunks_from(page, s)
    print("script chunks:", len(srcs))
    for u in srcs:
        print("   ", u[:110])

    findings: dict[str, set[str]] = {}
    paths: set[str] = set()

    for u in srcs[:30]:
        try:
            c = s.get(u, timeout=25)
        except Exception:
            continue
        text = c.text
        if "passport" not in text.lower():
            continue
        print("\n--- %s (%d bytes) ---" % (u.rsplit("/", 1)[-1], len(c.content)))
        for rx, label in INTERESTING:
            for m in re.finditer(rx, text):
                value = m.group(1)
                if label == "passport_path":
                    if value.count("/") >= 2 and "sso" not in value:
                        paths.add(value)
                else:
                    findings.setdefault(label, set()).add(value)

    print("\n=== findings ===")
    for label, values in sorted(findings.items()):
        print("  %-22s %s" % (label, sorted(values)[:8]))

    print("\n=== passport paths seen on the web ===")
    for p in sorted(paths)[:40]:
        print("  ", p)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
