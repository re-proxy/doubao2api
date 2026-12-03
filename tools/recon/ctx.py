"""Print readable context around regex matches in (minified) JS files."""
import argparse
import os
import re
import sys

ap = argparse.ArgumentParser()
ap.add_argument("pattern")
ap.add_argument("path", nargs="?", default="bizpak")
ap.add_argument("--before", type=int, default=300)
ap.add_argument("--after", type=int, default=700)
ap.add_argument("--limit", type=int, default=6, help="max matches per file")
ap.add_argument("--files", type=int, default=5, help="max files")
args = ap.parse_args()

rx = re.compile(args.pattern)
files = []
if os.path.isdir(args.path):
    files = [os.path.join(args.path, f) for f in sorted(os.listdir(args.path)) if f.endswith((".js", ".bin"))]
else:
    files = [args.path]

shown = 0
for fp in files:
    try:
        txt = open(fp, encoding="utf-8", errors="replace").read()
    except Exception:
        continue
    ms = list(rx.finditer(txt))
    if not ms:
        continue
    print("\n===== %s  (%d matches)" % (fp, len(ms)))
    for m in ms[: args.limit]:
        s = max(0, m.start() - args.before)
        e = min(len(txt), m.end() + args.after)
        chunk = txt[s:e]
        chunk = chunk.replace(";", ";\n").replace("},", "},\n").replace("{", "{\n")
        print("--- @%d ---" % m.start())
        print(chunk)
    shown += 1
    if shown >= args.files:
        break
