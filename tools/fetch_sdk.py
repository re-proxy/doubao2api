"""Fetch the signature SDK from the *official* client package.

Why not just commit the SDK: it is ByteDance's minified proprietary code, and it
rotates with client releases. A pinned copy in a public repo is both a licensing
problem and a silent-breakage risk. So we derive it on demand instead:

    installer (.exe)  ->  PE .rsrc  ->  zstd frame  ->  tar  ->  biz.pak  ->  SDK

Both paths end at the same artifact, verified by SHA-256:

    python tools/fetch_sdk.py --local <installer.exe>     # use a file you have
    python tools/fetch_sdk.py --version 2.37.18           # download from the CDN
    python tools/fetch_sdk.py --list                      # what is in the pak

Version discovery: there is **no** public "latest version" endpoint (probed:
/download is a SPA, /latest.json and /manifest.json 404, the updater binary has
no client-update URL). The version has to come from the official download page
or from an installed client; that is why `--check` exists — see below.

Rotation: `--check` re-runs the signer self-test. If signing starts failing after
a client release, bump the version and re-run this script; nothing else changes.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import struct
import sys
import tarfile
import tempfile
import time
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent.parent
VENDOR = ROOT / "signer" / "vendor"
SDK_OUT = VENDOR / "webmssdk.js"
PROVENANCE = VENDOR / "PROVENANCE.md"

CDN = "https://lf-flow-web-cdn.doubao.com/obj/flow-doubao/doubao_pc/{v}/Doubao_installer_{v}.exe"
ZSTD_MAGIC = b"\x28\xb5\x2f\xfd"
SDK_MARKERS = (b"window.byted_acrawler", b"frontierSign")


# --------------------------------------------------------------------------- #
# PE -> .rsrc
# --------------------------------------------------------------------------- #
def pe_rsrc(path: Path) -> tuple[int, int]:
    """Return (offset, size) of the .rsrc section."""
    with path.open("rb") as fh:
        head = fh.read(4096)
        if head[:2] != b"MZ":
            raise SystemExit("%s is not a PE file" % path.name)
        e_lfanew = struct.unpack_from("<I", head, 0x3C)[0]
        fh.seek(e_lfanew)
        nt = fh.read(24 + 240)
        if nt[:4] != b"PE\0\0":
            raise SystemExit("no PE signature at 0x%x" % e_lfanew)
        n_sections = struct.unpack_from("<H", nt, 6)[0]
        size_opt = struct.unpack_from("<H", nt, 20)[0]
        table_at = e_lfanew + 24 + size_opt
        fh.seek(table_at)
        for _ in range(n_sections):
            raw = fh.read(40)
            if len(raw) < 40:
                break
            name = raw[:8].rstrip(b"\0")
            if name == b".rsrc":
                size, ptr = struct.unpack_from("<I", raw, 16)[0], struct.unpack_from("<I", raw, 20)[0]
                return ptr, size
    raise SystemExit("no .rsrc section")


def find_zstd(path: Path, offset: int, size: int, chunk: int = 1 << 22) -> int:
    """Scan the .rsrc section for the first zstd frame magic."""
    end = offset + size
    with path.open("rb") as fh:
        fh.seek(offset)
        pos = offset
        prev = b""
        while pos < end:
            buf = fh.read(min(chunk, end - pos))
            if not buf:
                break
            hay = prev + buf
            i = hay.find(ZSTD_MAGIC)
            if i >= 0:
                return pos - len(prev) + i
            prev = hay[-4:]
            pos += len(buf)
    raise SystemExit("no zstd frame inside .rsrc")


# --------------------------------------------------------------------------- #
# zstd -> tar -> biz.pak
# --------------------------------------------------------------------------- #
def extract_pak(installer: Path, workdir: Path) -> tuple[Path, str]:
    import zstandard

    off, size = pe_rsrc(installer)
    print("  .rsrc at 0x%x (%d MB)" % (off, size // (1 << 20)))
    zoff = find_zstd(installer, off, size)
    print("  zstd frame at 0x%x" % zoff)

    out = workdir / "biz.pak"
    with installer.open("rb") as fh:
        fh.seek(zoff)
        dctx = zstandard.ZstdDecompressor(max_window_size=1 << 31)
        with dctx.stream_reader(fh) as reader:
            with tarfile.open(fileobj=reader, mode="r|") as tar:
                for member in tar:
                    if member.name.endswith("local_webcontents/biz/biz.pak"):
                        src = tar.extractfile(member)
                        if src is None:
                            continue
                        with out.open("wb") as dst:
                            while True:
                                buf = src.read(1 << 22)
                                if not buf:
                                    break
                                dst.write(buf)
                        return out, member.name
    raise SystemExit("biz.pak not found inside the package")


def parse_pak(pak: Path) -> list[tuple[int, int, bytes]]:
    """Return [(entry_id, offset, payload)] for every entry."""
    data = pak.read_bytes()
    entries: list[tuple[int, int]] = []
    pos, prev = 12, 0
    while pos + 6 <= len(data):
        rid, off = struct.unpack_from("<HI", data, pos)
        if off < prev or off > len(data):
            break
        entries.append((rid, off))
        prev = off
        pos += 6
        if len(entries) > 500_000:
            break
    out = []
    for i, (rid, off) in enumerate(entries):
        end = entries[i + 1][1] if i + 1 < len(entries) else len(data)
        blob = data[off:end]
        if blob[:2] == b"\x1f\x8b":
            import gzip

            try:
                blob = gzip.decompress(blob)
            except Exception:
                continue
        out.append((rid, off, blob))
    return out


def pick_sdk(entries: list[tuple[int, int, bytes]]) -> tuple[int, int, bytes] | None:
    best = None
    for rid, off, blob in entries:
        if not all(m in blob for m in SDK_MARKERS):
            continue
        if best is None or len(blob) < len(best[2]):
            best = (rid, off, blob)
    return best


# --------------------------------------------------------------------------- #
# download
# --------------------------------------------------------------------------- #
def download(version: str, dest: Path) -> Path:
    import requests

    url = CDN.format(v=version)
    print("downloading %s" % url)
    with requests.get(url, stream=True, timeout=120) as r:
        r.raise_for_status()
        total = int(r.headers.get("Content-Length") or 0)
        done = 0
        t0 = time.time()
        with dest.open("wb") as fh:
            for chunk in r.iter_content(1 << 22):
                fh.write(chunk)
                done += len(chunk)
                if total and done % (64 << 20) < (1 << 22):
                    pct = 100.0 * done / total
                    print("  %5.1f%%  %d/%d MB  %.0fs" % (pct, done >> 20, total >> 20, time.time() - t0))
    return dest


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for buf in iter(lambda: fh.read(1 << 22), b""):
            h.update(buf)
    return h.hexdigest()


# --------------------------------------------------------------------------- #
# main
# --------------------------------------------------------------------------- #
def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--version", help="client version, e.g. 2.37.18 (downloads from the official CDN)")
    ap.add_argument("--local", help="path to an installer .exe you already have")
    ap.add_argument("--list", action="store_true", help="list pak entries and exit")
    ap.add_argument("--check", action="store_true", help="verify the vendored SDK still signs")
    ap.add_argument("--force", action="store_true", help="overwrite an existing vendor file")
    ap.add_argument("--keep", action="store_true", help="keep the downloaded installer")
    ap.add_argument("--workdir", help="scratch dir (default: <repo>/build/sdk-work)")
    args = ap.parse_args()

    if args.check:
        return run_check()

    if not (args.version or args.local):
        ap.error("give --version or --local")

    # The system temp dir is not writable under the DSH sandbox (and is often
    # tiny inside containers), so scratch space lives under the repo by default.
    workdir = Path(args.workdir) if args.workdir else (ROOT / "build" / "sdk-work")
    workdir.mkdir(parents=True, exist_ok=True)
    installer = Path(args.local) if args.local else workdir / ("Doubao_installer_%s.exe" % args.version)
    try:
        if args.local:
            if not installer.is_file():
                raise SystemExit("not found: %s" % installer)
            print("using local installer %s (%.0f MB)" % (installer.name, installer.stat().st_size / (1 << 20)))
        else:
            download(args.version, installer)

        pak, member = extract_pak(installer, workdir)
        print("  pak from %s (%.1f MB)" % (member, pak.stat().st_size / (1 << 20)))

        entries = parse_pak(pak)
        print("  pak entries: %d" % len(entries))
        if args.list:
            hits = [(rid, len(b)) for rid, _, b in entries if all(m in b for m in SDK_MARKERS)]
            print("  SDK candidates:", hits[:10])
            return 0

        found = pick_sdk(entries)
        if not found:
            raise SystemExit("no entry carries the SDK markers")
        rid, off, blob = found
        digest = hashlib.sha256(blob).hexdigest()
        print("  SDK entry id=%d offset=0x%x bytes=%d" % (rid, off, len(blob)))
        print("  sha256 %s" % digest)

        VENDOR.mkdir(parents=True, exist_ok=True)
        if SDK_OUT.exists() and not args.force:
            old = sha256(SDK_OUT)
            if old == digest:
                print("  vendor already up to date")
            else:
                print("  vendor differs (old %s); pass --force to replace" % old[:16])
                return 2
        else:
            SDK_OUT.write_bytes(blob)
            print("  wrote %s" % SDK_OUT.relative_to(ROOT))

        PROVENANCE.write_text(
            "# Vendor provenance — webmssdk.js\n\n"
            "ByteDance's `webmssdk` (`window.byted_acrawler`), extracted verbatim from the\n"
            "official Doubao client package. Not written or modified by this project.\n\n"
            "| field | value |\n| --- | --- |\n"
            "| client version | %s |\n"
            "| installer sha256 | %s |\n"
            "| pak entry id | %d |\n"
            "| pak entry offset | 0x%x |\n"
            "| sdk bytes | %d |\n"
            "| sdk sha256 | %s |\n"
            "| generated | %s |\n\n"
            "Regenerate with:\n\n```\npython tools/fetch_sdk.py --version <ver>\n```\n"
            % (args.version or "(local file)",
               sha256(installer) if installer.exists() else "-",
               rid, off, len(blob), digest,
               time.strftime("%Y-%m-%d %H:%M:%S")),
            encoding="utf-8")
        print("  wrote %s" % PROVENANCE.relative_to(ROOT))
        return 0
    finally:
        if not args.keep and not args.local:
            try:
                installer.unlink()
            except OSError:
                pass
        try:
            for p in workdir.iterdir():
                if p.is_file() and p.name != installer.name:
                    p.unlink()
        except OSError:
            pass


def run_check() -> int:
    """Re-run the signer self-test: does the vendored SDK still produce X-Bogus?"""
    import subprocess

    selftest = ROOT / "signer" / "selftest.js"
    if not SDK_OUT.exists():
        print("no vendored SDK at %s — run --version <ver> first" % SDK_OUT)
        return 1
    print("vendored SDK sha256: %s" % sha256(SDK_OUT))
    res = subprocess.run(["node", str(selftest)], cwd=str(ROOT / "signer"),
                         capture_output=True, text=True)
    out = (res.stdout or "") + (res.stderr or "")
    for line in out.splitlines():
        if line.startswith(("OK:", "ERROR", "sdk ", "a_bogus")):
            print("  " + line)
    if res.returncode != 0:
        print("\nSDK no longer signs — the client likely shipped a new webmssdk.")
        print("Refresh it:  python tools/fetch_sdk.py --version <new version> --force")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
