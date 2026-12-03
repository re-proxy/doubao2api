"""Extract ASCII strings from a binary, with offsets. Optionally grep a regex."""
import sys
import re
import argparse

ap = argparse.ArgumentParser()
ap.add_argument("path")
ap.add_argument("--grep", default=None)
ap.add_argument("--min", type=int, default=6)
ap.add_argument("--max-len", type=int, default=400)
ap.add_argument("--limit", type=int, default=200)
ap.add_argument("--context", type=int, default=0, help="also print N chars around match")
args = ap.parse_args()

rx = re.compile(args.grep, re.I) if args.grep else None
pat = re.compile(rb"[\x20-\x7e]{%d,}" % args.min)

n = 0
with open(args.path, "rb") as fh:
    data = fh.read()

for m in pat.finditer(data):
    s = m.group().decode("latin-1")
    if len(s) > args.max_len:
        continue
    if rx and not rx.search(s):
        continue
    n += 1
    print("0x%08x  %s" % (m.start(), s))
    if n >= args.limit:
        print("... truncated at %d" % args.limit)
        break
print("matches printed: %d" % n)
