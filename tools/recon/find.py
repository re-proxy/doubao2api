"""Locate patterns across the extracted pack: prints file + offsets only (no huge lines)."""
import os
import re
import sys
import argparse

ap = argparse.ArgumentParser()
ap.add_argument("patterns", nargs="+")
ap.add_argument("--dir", default="bizpak")
ap.add_argument("--max-files", type=int, default=12)
ap.add_argument("--out", default=None)
args = ap.parse_args()

_lines = []
_out = open(args.out, "w", encoding="utf-8") if args.out else None


def emit(s=""):
    if _out:
        _out.write(s + "\n")
    else:
        print(s)

rxs = [(p, re.compile(p)) for p in args.patterns]
hits = {p: [] for p in args.patterns}

for fn in sorted(os.listdir(args.dir)):
    if not fn.endswith((".js", ".bin")):
        continue
    fp = os.path.join(args.dir, fn)
    try:
        txt = open(fp, encoding="utf-8", errors="replace").read()
    except Exception:
        continue
    for p, rx in rxs:
        for m in rx.finditer(txt):
            hits[p].append((fn, m.start(), len(txt)))
            if len(hits[p]) > 400:
                break

for p in args.patterns:
    hs = hits[p]
    emit("")
    emit("### %s  -> %d hits in %d files" % (p, len(hs), len({h[0] for h in hs})))
    seen = {}
    for fn, off, sz in hs:
        seen.setdefault(fn, []).append(off)
    for fn, offs in list(seen.items())[: args.max_files]:
        emit("   %-22s size=%-9d offsets=%s" % (fn, sz, offs[:6]))

if _out:
    _out.close()
