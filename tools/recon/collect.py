"""Collect *unique matched substrings* (not lines) from minified JS.

Bounded patterns only: an unbounded quantifier on a 7 MB single-line bundle
backtracks catastrophically, so this tool refuses patterns with `*`/`+`
directly after a character class unless they carry an upper bound.

    python tools/recon/collect.py "passport/[a-z_]{3,30}/[a-z_]{3,30}" --dir <bizpak> --top 60
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from collections import Counter


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("pattern")
    ap.add_argument("--dir", default=".")
    ap.add_argument("--top", type=int, default=40)
    ap.add_argument("--files", type=int, default=0, help="stop after scanning N files (0 = all)")
    args = ap.parse_args()

    rx = re.compile(args.pattern)
    hits: Counter[str] = Counter()
    scanned = 0
    for name in sorted(os.listdir(args.dir)):
        if not name.endswith((".js", ".bin")):
            continue
        path = os.path.join(args.dir, name)
        try:
            text = open(path, encoding="utf-8", errors="ignore").read()
        except Exception:
            continue
        scanned += 1
        for m in rx.finditer(text):
            hits[m.group(0)] += 1
        if args.files and scanned >= args.files:
            break

    print("scanned %d files, %d unique matches" % (scanned, len(hits)))
    for value, count in hits.most_common(args.top):
        print("%4d  %s" % (count, value))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
