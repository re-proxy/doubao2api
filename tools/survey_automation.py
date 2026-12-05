"""Summarise the client's private automation SDKs (offline, read-only).

`app/task-mode-resource/python-packages/` contains the real source of the
"operate my computer / browser" features. Reading it is safe and free; there is
no need to guess from minified JS.

    python tools/survey_automation.py
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

PKGS = Path(r"F:\Doubao_sandbox\app\task-mode-resource\python-packages")


def public_tools(api: Path) -> list[str]:
    text = api.read_text(encoding="utf-8", errors="replace")
    out: list[str] = []
    for m in re.finditer(r"PUBLIC_TOOLS\s*(?::[^=]+)?=\s*", text):
        tail = text[m.end():m.end() + 6000]
        for name in re.findall(r'["\']([a-z][a-z0-9_]{2,40})["\']', tail):
            if name not in out:
                out.append(name)
        break
    return out


def defs_in(path: Path) -> list[str]:
    text = path.read_text(encoding="utf-8", errors="replace")
    return re.findall(r"^def ([a-z][a-z0-9_]*)\(", text, re.M)


def docstring_head(path: Path, n: int = 6) -> list[str]:
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    out = []
    for line in lines[:n]:
        out.append(line.rstrip())
    return out


def main() -> int:
    print("=== aha_browser_use ===")
    api = PKGS / "aha_browser_use" / "_api.py"
    tools = public_tools(api)
    print("PUBLIC_TOOLS (%d):" % len(tools))
    for i in range(0, len(tools), 6):
        print("  " + "  ".join("%-22s" % t for t in tools[i:i + 6]))
    print()
    for f in sorted((PKGS / "aha_browser_use").glob("*.py")):
        funcs = defs_in(f)
        print("%-18s %2d defs  %s" % (f.name, len(funcs),
                                      ", ".join(funcs[:6]) + (" …" if len(funcs) > 6 else "")))

    print("\n=== gac_runtime ===")
    gac = PKGS / "gac_runtime"
    for d in sorted(p for p in gac.iterdir() if p.is_dir()):
        files = list(d.rglob("*.py"))
        print("%-22s %2d py files" % (d.name, len(files)))
    for f in sorted(gac.glob("*.py")):
        print("  %-30s %d lines" % (f.name, len(f.read_text(encoding="utf-8",
                                                           errors="replace").splitlines())))

    print("\n=== computer_use entry points ===")
    for cand in gac.rglob("computer_use*.py"):
        print(" ", cand.relative_to(gac))
        for line in docstring_head(cand, 5):
            print("     " + line)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
