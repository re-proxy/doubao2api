"""Extract and dedupe API-ish path strings from a binary."""
import re
import sys
import argparse

ap = argparse.ArgumentParser()
ap.add_argument("path")
ap.add_argument("--prefix", default=r"/(samantha|alice|top|api|passport)/")
ap.add_argument("--out", default=None)
args = ap.parse_args()

data = open(args.path, "rb").read()
# printable runs
runs = re.finditer(rb"[\x20-\x7e]{5,300}", data)
rx = re.compile(args.prefix)
found = {}
for m in runs:
    s = m.group().decode("latin-1")
    for mm in rx.finditer(s):
        # take the path chunk: from match to first char not in path charset
        chunk = s[mm.start():]
        stop = re.search(r"[^A-Za-z0-9_/\-.{}?=&%:\[\]]", chunk)
        if stop:
            chunk = chunk[: stop.start()]
        if len(chunk) < 6:
            continue
        found.setdefault(chunk, 0)
        found[chunk] += 1

items = sorted(found.items())
print("unique paths: %d" % len(items))
for k, v in items:
    print("%3d  %s" % (v, k))
if args.out:
    with open(args.out, "w", encoding="utf-8") as fh:
        for k, _ in items:
            fh.write(k + "\n")
    print("written %s" % args.out)
