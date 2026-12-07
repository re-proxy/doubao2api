"""Is the Doubao desktop client a CEF/Chromium shell, and does login happen inside it?

Evidence so far:
    app/Doubao.dll            320 MB   (statically linked Chromium)
    app/liblESv2.dll          ANGLE, Chromium's GL layer
    app/doubao_{100,200}_percent.pak, resources.pak, af.pak, am.pak, ar.pak ...
                              CEF/Chromium resource + locale bundles
    app/Doubao_browser_proxy.exe, Doubao_proxy.exe, ghelper.exe
                              helper processes typical of a Chromium multi-process tree

If this is a CEF shell, the login page is rendered INSIDE the client's own embedded
Chromium — there is no external browser to launch. That would also explain every
rejection we hit from plain HTTP: the login flow expects a real browser context
(WebGL/canvas fingerprint, CEF process, dtrait handshake) rather than a raw request.

This scans the shipped binaries for the tell-tale CEF/Chromium markers.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

APP = Path(r"F:\Doubao_sandbox\app")

# markers that only appear in a Chromium/CEF build
MARKERS = [
    (rb"CEF", "CEF"),
    (rb"Chromium", "Chromium"),
    (rb"chrome_renderer", "renderer process"),
    (rb"--type=renderer", "chromium switch"),
    (rb"Content Browser Client", "chromium internals"),
    (rb"libcef", "libcef"),
    (rb"electron", "electron"),
    (rb"icu_utils", "ICU (chromium)"),
    (rb"v8::internal", "V8"),
    (rb"blink::", "Blink"),
]

TARGETS = [
    APP / "Doubao.dll",
    APP / "Doubao.exe",
    APP / "Doubao_browser_proxy.exe",
    APP / "Doubao_proxy.exe",
    APP / "ghelper.exe",
]


def scan(path: Path) -> dict[str, int]:
    found: dict[str, int] = {}
    try:
        blob = path.read_bytes()
    except Exception as e:
        print("  cannot read:", e)
        return found
    # scan in chunks to keep memory reasonable on the 320 MB DLL
    for marker, label in MARKERS:
        count = blob.count(marker)
        if count:
            found[label] = count
    return found


def main() -> int:
    for path in TARGETS:
        if not path.exists():
            print("%-28s MISSING" % path.name)
            continue
        size = path.stat().st_size / (1024 * 1024)
        hits = scan(path)
        print("\n%-28s %6.1f MB" % (path.name, size))
        if hits:
            for label, count in sorted(hits.items(), key=lambda kv: -kv[1]):
                print("    %-22s %d hits" % (label, count))
        else:
            print("    (no Chromium markers found in this file)")

    print("\n=== resource / locale bundles (CEF signature) ===")
    paks = sorted(APP.glob("*.pak"))
    locales = [p.name for p in paks if re.fullmatch(r"[a-z]{2}(-[A-Z]{2})?\.pak", p.name)]
    print("  total .pak files      :", len(paks))
    print("  locale paks           :", len(locales), "->", ", ".join(locales[:8]), "...")
    for name in ("resources.pak", "doubao_100_percent.pak", "doubao_200_percent.pak"):
        p = APP / name
        if p.exists():
            print("  %-26s %6.1f MB  (Chromium resource bundle)" % (name, p.stat().st_size / 1048576))

    print("\n=== process helpers ===")
    for p in sorted(APP.glob("*.exe")):
        if re.search(r"proxy|helper|host|router", p.name, re.I):
            print("  %-30s %5.1f MB" % (p.name, p.stat().st_size / 1048576))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
