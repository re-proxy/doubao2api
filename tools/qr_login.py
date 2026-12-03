#!/usr/bin/env python
"""Terminal QR login for doubao.com -> .doubao_session.json

Usage:
    python tools/qr_login.py --out .doubao_session.json [--no-open]

The QR is printed as an ASCII block (decoded from the PNG with stdlib zlib,
no Pillow) and also written to ``qr.png`` next to the session file so it can be
scanned from a phone or opened with the default viewer.
"""

from __future__ import annotations

import argparse
import os
import struct
import sys
import time
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from doubao_client.auth import AuthError, QRLogin, png_size  # noqa: E402
from doubao_client.session import Session  # noqa: E402


# --------------------------------------------------------------------------- #
# minimal PNG decoder (8-bit, non-interlaced: gray / RGB / RGBA / gray+alpha)
# --------------------------------------------------------------------------- #
def _paeth(a: int, b: int, c: int) -> int:
    p = a + b - c
    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    if pb <= pc:
        return b
    return c


def png_luma(data: bytes) -> tuple[int, int, list[list[int]]]:
    """Return (width, height, rows-of-luminance) for an 8-bit PNG."""
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("not a PNG")
    pos = 8
    width = height = 0
    color_type = bit_depth = interlace = 0
    idat = bytearray()
    while pos + 8 <= len(data):
        (length,) = struct.unpack(">I", data[pos:pos + 4])
        ctype = data[pos + 4:pos + 8]
        body = data[pos + 8:pos + 8 + length]
        pos += 12 + length
        if ctype == b"IHDR":
            width, height, bit_depth, color_type, _comp, _filt, interlace = struct.unpack(
                ">IIBBBBB", body[:13])
        elif ctype == b"IDAT":
            idat += body
        elif ctype == b"IEND":
            break
    if bit_depth != 8 or interlace != 0:
        raise ValueError("unsupported PNG (bit depth %d, interlace %d)" % (bit_depth, interlace))
    channels = {0: 1, 2: 3, 4: 2, 6: 4}.get(color_type)
    if channels is None:
        raise ValueError("unsupported PNG colour type %d" % color_type)

    raw = zlib.decompress(bytes(idat))
    stride = width * channels
    rows: list[bytearray] = []
    prev = bytearray(stride)
    off = 0
    for _ in range(height):
        ftype = raw[off]
        off += 1
        line = bytearray(raw[off:off + stride])
        off += stride
        if ftype == 1:      # Sub
            for i in range(channels, stride):
                line[i] = (line[i] + line[i - channels]) & 0xFF
        elif ftype == 2:    # Up
            for i in range(stride):
                line[i] = (line[i] + prev[i]) & 0xFF
        elif ftype == 3:    # Average
            for i in range(stride):
                left = line[i - channels] if i >= channels else 0
                line[i] = (line[i] + ((left + prev[i]) >> 1)) & 0xFF
        elif ftype == 4:    # Paeth
            for i in range(stride):
                left = line[i - channels] if i >= channels else 0
                upleft = prev[i - channels] if i >= channels else 0
                line[i] = (line[i] + _paeth(left, prev[i], upleft)) & 0xFF
        rows.append(line)
        prev = line

    luma: list[list[int]] = []
    for line in rows:
        out = []
        for x in range(width):
            base = x * channels
            if channels == 1:
                out.append(line[base])
            elif channels == 2:
                out.append(line[base])
            else:
                r, g, b = line[base], line[base + 1], line[base + 2]
                out.append((r * 299 + g * 587 + b * 114) // 1000)
        luma.append(out)
    return width, height, luma


def _module_size(width: int, height: int, luma: list[list[int]]) -> int:
    """Smallest dark run on any scan line ~= one QR module (px)."""
    best = 0
    step_y = max(1, height // 64)
    for y in range(0, height, step_y):
        row = luma[y]
        x = 0
        while x < width:
            if row[x] < 128:
                run = 0
                while x + run < width and row[x + run] < 128:
                    run += 1
                if run and (not best or run < best):
                    best = run
                x += run
            else:
                x += 1
    return best


def render_ascii(data: bytes, columns: int = 41, dark: float = 128.0) -> str:
    """Render the QR as `##` / `  ` blocks, one cell per QR module.

    The module grid is recovered from the image (smallest dark run + first dark
    pixel), which gives a crisp square QR in a terminal without any image
    library.  Falls back to a nearest-neighbour downsample if the grid cannot
    be recovered.
    """
    width, height, luma = png_luma(data)
    module = _module_size(width, height, luma)
    if module and width > 2 * module and height > 2 * module:
        ox = oy = 0
        for x in range(width):
            if luma[0][x] < dark:
                ox = x
                break
        for y in range(height):
            if any(v < dark for v in luma[y]):
                oy = y
                ox = min(ox, next((x for x, v in enumerate(luma[y]) if v < dark), ox))
                break
        n = int(round(max(width - 2 * ox, height - 2 * oy) / float(module)))
        if 21 <= n <= 177:
            lines = []
            border = ["  "] * (n + 2)
            lines.append("".join(border))
            for r in range(n):
                y = min(height - 1, oy + int((r + 0.5) * module))
                row = luma[y]
                cells = ["  "]
                for c in range(n):
                    x = min(width - 1, ox + int((c + 0.5) * module))
                    cells.append("##" if row[x] < dark else "  ")
                cells.append("  ")
                lines.append("".join(cells))
            lines.append("".join(border))
            return "\n".join(lines)

    # fallback: nearest-neighbour downsample
    step = width / float(columns)
    out = []
    for row in range(int(round(height / step))):
        y = min(height - 1, int((row + 0.5) * step))
        src = luma[y]
        cells = []
        for col in range(columns):
            x = min(width - 1, int((col + 0.5) * step))
            cells.append("##" if src[x] < dark else "  ")
        out.append("".join(cells).rstrip())
    return "\n".join(out)


# --------------------------------------------------------------------------- #
def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Headless QR login for doubao.com")
    ap.add_argument("--out", default=".doubao_session.json", help="session file to write")
    ap.add_argument("--png", default="", help="where to save the QR PNG (default: next to --out)")
    ap.add_argument("--no-open", action="store_true", help="do not open the PNG with the OS viewer")
    ap.add_argument("--no-ascii", action="store_true", help="do not render the QR in the terminal")
    ap.add_argument("--width", type=int, default=41, help="ASCII QR width in cells (default 41)")
    ap.add_argument("--timeout", type=float, default=180.0, help="overall deadline in seconds")
    ap.add_argument("--interval", type=float, default=1.5, help="poll interval in seconds")
    args = ap.parse_args(argv)

    out_path = Path(args.out).expanduser()
    png_path = Path(args.png).expanduser() if args.png else out_path.parent / "qr.png"
    png_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    state = {"n": 0}

    def on_qr(png: bytes, url: str) -> None:
        state["n"] += 1
        png_path.write_bytes(png)
        try:
            width, height = png_size(png)
        except AuthError:
            width = height = -1
        print()
        print("=== QR #%d  (%d bytes, %dx%d px) ===" % (state["n"], len(png), width, height))
        print("scan target: %s" % url)
        print("png saved  : %s" % png_path)
        if not args.no_ascii:
            try:
                print(render_ascii(png, columns=args.width))
            except Exception as exc:  # decoder is best-effort
                print("(terminal render unavailable: %s - open the PNG instead)" % exc)
        if not args.no_open:
            try:
                os.startfile(str(png_path))  # type: ignore[attr-defined]
            except Exception:
                pass  # headless / non-Windows: the ASCII + path are enough
        print("waiting for the phone to scan and confirm ...")

    session = Session()
    print("starting QR login against https://www.doubao.com (no browser involved)")

    def _report(message: str) -> None:
        print("  - %s" % message)

    try:
        # Drive poll() directly (instead of login_with_qr) so the CLI can show
        # progress lines as the phone scans / confirms.  Same policy as
        # login_with_qr: refresh the QR when it expires, at most 5 times.
        login = QRLogin(session)
        deadline = time.monotonic() + args.timeout
        qr = login.create()
        on_qr(qr["qr_png"], qr["qr_url"])
        last = ""
        refreshes = 0
        while True:
            if time.monotonic() > deadline:
                raise AuthError("timed out after %.0fs" % args.timeout)
            res = login.poll(qr["ticket"])
            if res["status"] != last:
                _report("%s: %s" % (res["status"], res["message"]))
                last = res["status"]
            if res["status"] == "confirmed":
                session = login.session
                break
            if res["status"] == "expired":
                refreshes += 1
                if refreshes > 5:
                    raise AuthError("QR expired repeatedly; giving up")
                qr = login.create()
                on_qr(qr["qr_png"], qr["qr_url"])
                last = ""
                continue
            if res["status"] == "failed":
                raise AuthError(res["message"])
            time.sleep(args.interval)
    except AuthError as exc:
        print("\nLOGIN FAILED: %s" % exc)
        return 2
    except KeyboardInterrupt:
        print("\naborted")
        return 130

    session.note = "qr login via doubao_client.auth"
    path = session.save(out_path)
    print("\nlogged in.")
    print("session saved to %s" % path)
    names = sorted(session.cookies)
    print("cookies (%d):" % len(names))
    for name in names:
        value = session.cookies[name]
        short = value if len(value) <= 6 else value[:6] + ".."
        print("  %-28s %s" % (name, short))
    missing = [c for c in ("sessionid", "ttwid", "passport_csrf_token") if not session.cookies.get(c)]
    if missing:
        print("warning: missing key cookie(s): %s" % ", ".join(missing))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
