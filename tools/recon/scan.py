"""Scan a large binary for multiple byte patterns at once; print offsets + surrounding printable strings."""
import sys
import re
import argparse

ap = argparse.ArgumentParser()
ap.add_argument("path")
ap.add_argument("patterns", nargs="+")
ap.add_argument("--limit", type=int, default=8)
ap.add_argument("--window", type=int, default=160)
args = ap.parse_args()

data = open(args.path, "rb").read()
print("size=%d" % len(data))
for p in args.patterns:
    pb = p.encode()
    offs = []
    start = 0
    while True:
        i = data.find(pb, start)
        if i < 0:
            break
        offs.append(i)
        start = i + 1
        if len(offs) >= args.limit:
            break
    print("\n### %s  hits>=%d" % (p, len(offs)))
    for i in offs:
        s = max(0, i - args.window // 2)
        e = min(len(data), i + len(pb) + args.window // 2)
        chunk = data[s:e]
        txt = "".join(chr(c) if 32 <= c < 127 else "." for c in chunk)
        print("0x%08x %s" % (i, txt))
