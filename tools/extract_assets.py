#!/usr/bin/env python3
"""Re-derive the Doubao client's signing SDK (``webmssdk``) from the shipped
installer output, so the whole pipeline is reproducible from ``biz.pak``.

What it does
------------
1. Parses ``app/local_webcontents/biz/biz.pak`` (a Chromium-PAK-like archive):

   * 12-byte header;
   * then back-to-back ``(u16 entry_id, u32 offset)`` records;
   * the data of entry *i* is ``data[offset_i : offset_{i+1}]`` (the last entry
     runs to EOF);
   * most payloads are gzip-compressed JavaScript.

   The parsing rules mirror the recon script the archive layout was reverse
   engineered with (``recon/extract_pak.py``), and entries are named the same
   way (``e%05d_%d`` = ``e<index>_<entry_id>``) so the two trees line up.

2. Extracts every entry to ``--out`` (default ``build/bizpak``), gunzipping
   gzip payloads and writing an ``index.txt``.

3. Auto-detects the signature SDK: among entries whose payload is decodable
   UTF-8 text containing BOTH ``window.byted_acrawler`` and ``frontierSign``,
   it picks the smallest (single-expression wins over bundles that merely
   reference the SDK).

4. Copies that payload verbatim (byte-identical, no re-encoding) to
   ``signer/vendor/webmssdk.js`` and writes ``signer/vendor/PROVENANCE.md``
   with the entry index/id, the source ``biz.pak`` SHA-256 and the vendor file
   SHA-256.

Usage
-----
    python tools/extract_assets.py                 # extract + vendor
    python tools/extract_assets.py --list          # read-only table, no writes
    python tools/extract_assets.py --force         # overwrite existing output
    python tools/extract_assets.py --pak PATH --out DIR --sdk-out FILE

Exit codes: 0 success, 1 unexpected error, 2 vendor file would change without
``--force`` (drift guard).

Standard library only; Python 3.10+.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import os
import struct
import sys
import zlib
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent  # doubao2api-client/
DEFAULT_PAK = ROOT.parent / "app" / "local_webcontents" / "biz" / "biz.pak"
DEFAULT_OUT = ROOT / "build" / "bizpak"
DEFAULT_SDK_OUT = ROOT / "signer" / "vendor" / "webmssdk.js"
DEFAULT_PROVENANCE = ROOT / "signer" / "vendor" / "PROVENANCE.md"

HEADER_LEN = 12
RECORD_LEN = 6  # u16 id + u32 offset, little endian
MAX_ENTRIES = 200_000  # sanity bound, mirrors recon/extract_pak.py

GZIP_MAGIC = b"\x1f\x8b"
MARK_ACRAWLER = b"window.byted_acrawler"
MARK_FRONTIER = b"frontierSign"

# Interesting strings for the --list table / candidate report.
INDICATORS = (
    (b"window.byted_acrawler", "acrawler"),
    (b"frontierSign", "frontier"),
    (b"byted_acrawler", "acrawler*"),
    (b"a_bogus", "a_bogus"),
    (b"X-MS-STUB", "stub"),
    (b"webmssdk", "webmssdk"),
    (b"bdms", "bdms"),
)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


@dataclass
class Entry:
    index: int
    entry_id: int
    offset: int
    raw: bytes  # exactly the bytes stored in the pak
    payload: bytes  # decoded bytes (gunzipped when gzip)
    encoding: str  # "gzip" | "raw" | "gzip-error"
    ext: str  # ".js" | ".bin"
    base: str  # "e05300_5943" (extension-less, matches recon/extract_pak.py)
    name: str  # "e05300_5943.js" (file name on disk)

    @property
    def text(self) -> str | None:
        """Decoded payload as text, or None if it is not valid UTF-8."""
        try:
            return self.payload.decode("utf-8")
        except UnicodeDecodeError:
            return None


def parse_pak(data: bytes) -> list[tuple[int, int]]:
    """Return ``[(entry_id, offset), ...]`` for every entry in the archive."""
    if len(data) < HEADER_LEN + RECORD_LEN:
        raise ValueError("not a biz.pak: file is %d bytes, shorter than a header" % len(data))
    entries: list[tuple[int, int]] = []
    pos = HEADER_LEN
    prev = 0
    while pos + RECORD_LEN <= len(data):
        entry_id, off = struct.unpack_from("<HI", data, pos)
        # Offsets are absolute and monotonically non-decreasing; anything else
        # means we have run past the table into payload bytes.
        if off < prev or off > len(data):
            break
        entries.append((entry_id, off))
        prev = off
        pos += RECORD_LEN
        if len(entries) >= MAX_ENTRIES:
            break
    if not entries:
        raise ValueError("biz.pak contains no parseable entry table")
    return entries


def decode_payload(blob: bytes) -> tuple[bytes, str]:
    if blob[:2] == GZIP_MAGIC:
        try:
            return gzip.decompress(blob), "gzip"
        except (OSError, EOFError, zlib.error):
            return blob, "gzip-error"
    return blob, "raw"


def pick_ext(payload: bytes, encoding: str) -> str:
    """Same naming rule as recon/extract_pak.py so both trees match file for file."""
    if encoding != "gzip":
        return ".bin"
    if payload[:2] in (b"PK", b"\x89P"):
        return ".bin"
    return ".js"


def read_entries(data: bytes) -> list[Entry]:
    table = parse_pak(data)
    out: list[Entry] = []
    for i, (entry_id, off) in enumerate(table):
        end = table[i + 1][1] if i + 1 < len(table) else len(data)
        blob = data[off:end]
        payload, encoding = decode_payload(blob)
        ext = pick_ext(payload, encoding)
        base = "e%05d_%d" % (i, entry_id)
        out.append(
            Entry(
                index=i,
                entry_id=entry_id,
                offset=off,
                raw=blob,
                payload=payload,
                encoding=encoding,
                ext=ext,
                base=base,
                name=base + ext,
            )
        )
    return out


def indicators_of(entry: Entry) -> list[str]:
    if entry.encoding == "raw" and entry.ext == ".bin":
        # Cheap pre-filter: most .bin entries are images/fonts/binaries.
        if b"\x00" in entry.payload[:4096]:
            return []
    tags = [tag for mark, tag in INDICATORS if mark in entry.payload]
    return tags


def find_sdk(entries: list[Entry]) -> tuple[list[Entry], Entry]:
    """Return (all candidates sorted smallest-first, winner)."""
    cands = [
        e
        for e in entries
        if e.ext == ".js"
        and MARK_ACRAWLER in e.payload
        and MARK_FRONTIER in e.payload
        and e.text is not None
    ]
    if not cands:
        raise SystemExit(
            "error: no entry contains both %r and %r -- wrong pak?" % (MARK_ACRAWLER, MARK_FRONTIER)
        )
    cands.sort(key=lambda e: (len(e.payload), e.index))
    return cands, cands[0]


def extract_all(entries: list[Entry], out_dir: Path, force: bool) -> tuple[int, int]:
    out_dir.mkdir(parents=True, exist_ok=True)
    written = skipped = 0
    index_lines: list[str] = []
    for e in entries:
        target = out_dir / e.name
        if target.exists() and target.stat().st_size == len(e.payload) and not force:
            skipped += 1
        else:
            with target.open("wb") as fh:
                fh.write(e.payload)
            written += 1
        index_lines.append("%s %d %s %d" % (e.base, e.entry_id, e.ext, len(e.payload)))
    with (out_dir / "index.txt").open("w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(index_lines))
    return written, skipped


def write_vendor(winner: Entry, sdk_out: Path, force: bool) -> str:
    """Copy the SDK payload byte-for-byte. Returns 'written' | 'unchanged'."""
    sdk_out.parent.mkdir(parents=True, exist_ok=True)
    if sdk_out.exists():
        existing = sdk_out.read_bytes()
        if existing == winner.payload:
            return "unchanged"
        if not force:
            print(
                "error: %s already exists and differs from entry %s; refusing to overwrite "
                "without --force" % (sdk_out, winner.name),
                file=sys.stderr,
            )
            raise SystemExit(2)
    with sdk_out.open("wb") as fh:
        fh.write(winner.payload)
    return "written"


def provenance_md(
    *,
    winner: Entry,
    cands: list[Entry],
    pak_path: Path,
    pak_size: int,
    pak_sha: str,
    vendor_path: Path,
    vendor_sha: str,
    entry_count: int,
) -> str:
    others = [c for c in cands if c is not winner]
    lines: list[str] = []
    add = lines.append

    add("# Vendor provenance — `webmssdk.js`")
    add("")
    add("This file is **vendor code copied verbatim** from the Doubao PC client that")
    add("ships on this machine. It is not written or modified by this project: it is")
    add("ByteDance's `webmssdk` signature SDK (`window.byted_acrawler`), extracted")
    add("byte-for-byte from the client's own resource archive. Do not edit it.")
    add("")
    add("## File")
    add("")
    add("| field | value |")
    add("| --- | --- |")
    add("| vendor file | `%s` |" % _rel(vendor_path))
    add("| vendor sha256 | `%s` |" % vendor_sha)
    add("| vendor bytes | %d |" % len(winner.payload))
    add("")
    add("## Source")
    add("")
    add("| field | value |")
    add("| --- | --- |")
    add("| source archive | `%s` |" % _rel(pak_path))
    add("| source archive sha256 | `%s` |" % pak_sha)
    add("| source archive bytes | %d |" % pak_size)
    add("| entries in archive | %d |" % entry_count)
    add("| entry index | %d |" % winner.index)
    add("| entry id | %d |" % winner.entry_id)
    add("| entry name (recon naming) | `%s` |" % winner.name)
    add("| entry offset in pak | %d |" % winner.offset)
    add("| storage encoding | `%s` |" % winner.encoding)
    add("| stored (compressed) bytes | %d |" % len(winner.raw))
    add("| decoded bytes | %d |" % len(winner.payload))
    add("| decoded sha256 | `%s` |" % sha256_bytes(winner.payload))
    add("")
    add("## How it was located")
    add("")
    add("`tools/extract_assets.py` is deterministic; re-run it to reproduce the file:")
    add("")
    add("```shell")
    add("python tools/extract_assets.py            # extract + vendor")
    add("python tools/extract_assets.py --list     # inspect the table, write nothing")
    add("```")
    add("")
    add("The steps it performs:")
    add("")
    add("1. Read `biz.pak` and hash it.")
    add("2. Parse the archive: 12-byte header, then back-to-back `(u16 entry_id,")
    add("   u32 offset)` little-endian records; entry *i* is")
    add("   `data[offset_i : offset_{i+1}]`, the last entry running to EOF.")
    add("3. Gunzip payloads that start with `1f 8b` (most entries), keep the rest raw.")
    add("4. Keep entries whose decoded payload is UTF-8 text containing **both**")
    add("   `window.byted_acrawler` and `frontierSign`.")
    add("5. Choose the **smallest** such entry. That is entry %d / id %d." % (winner.index, winner.entry_id))
    add("")
    add("### Candidates considered")
    add("")
    if others:
        add("| entry | bytes | sha256 | verdict |")
        add("| --- | --- | --- | --- |")
        add(
            "| `%s` | %d | `%s` | **chosen** (smallest) |"
            % (winner.name, len(winner.payload), sha256_bytes(winner.payload))
        )
        for c in others:
            add(
                "| `%s` | %d | `%s` | rejected: %d bytes larger |"
                % (c.name, len(c.payload), sha256_bytes(c.payload), len(c.payload) - len(winner.payload))
            )
    else:
        add("Only one entry matched; it is the chosen entry.")
    add("")
    add("The rule is \"the smallest payload that carries the whole SDK\", so the")
    add("vendor file stays the minimal artifact: the larger match also defines")
    add("`window.byted_acrawler` and also signs when loaded into jsdom (verified),")
    add("but it embeds ~358 KB of unrelated application code around the same SDK")
    add("core, which is exactly what we do not want to ship as a vendor file.")
    add("")
    add("## Why this entry")
    add("")
    add("Signature verified by `signer/selftest.js`: loading the payload into a jsdom")
    add("window with `url: https://www.doubao.com/chat/` exposes")
    add("`window.byted_acrawler` with `frontierSign`, and")
    add("`frontierSign({\"X-MS-STUB\": <md5>})` returns a non-empty `X-Bogus`.")
    add("")
    add("The client itself builds the same stub (`recon` note: module in")
    add("`local_webcontents` request layer, entry `e08577_9318` around offset 42430):")
    add("")
    add("```js")
    add('md5(`device_platform=${device_platform}&version_code=${version_code}` +')
    add('    `&access_key=${access_key}&fpid=${fpid}&aid=${aid}&ttwid=${ttwid}`)')
    add('// then: (bdms?.frontierSign || byted_acrawler.frontierSign)({"X-MS-STUB": stub})["X-Bogus"]')
    add("```")
    add("")
    add("It prefers `window.bdms.frontierSign` when the client has already installed")
    add("`bdms`, and otherwise falls back to `window.byted_acrawler.frontierSign` —")
    add("which is exactly what this vendored payload provides.")
    add("")
    return "\n".join(lines)


def _rel(path: Path) -> str:
    try:
        return path.resolve().relative_to(ROOT.parent.resolve()).as_posix()
    except ValueError:
        return str(path)


def cmd_list(entries: list[Entry], pak_path: Path, pak_sha: str) -> int:
    print("pak: %s" % pak_path)
    print("sha256: %s" % pak_sha)
    print("entries: %d" % len(entries))
    print()
    print("%7s %7s %10s %5s  %s" % ("index", "id", "bytes", "enc", "name / indicators"))
    for e in entries:
        tags = indicators_of(e)
        print(
            "%7d %7d %10d %5s  %-18s %s"
            % (e.index, e.entry_id, len(e.payload), e.encoding, e.name, ",".join(tags))
        )
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="extract_assets.py",
        description="Extract biz.pak and vendor the client's webmssdk (byted_acrawler) SDK.",
    )
    ap.add_argument("--pak", type=Path, default=DEFAULT_PAK, help="path to biz.pak (default: %(default)s)")
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT, help="extraction dir (default: %(default)s)")
    ap.add_argument(
        "--sdk-out",
        type=Path,
        default=DEFAULT_SDK_OUT,
        help="vendor file destination (default: %(default)s)",
    )
    ap.add_argument(
        "--provenance-out",
        type=Path,
        default=None,
        help="PROVENANCE.md destination (default: next to --sdk-out)",
    )
    ap.add_argument("--list", action="store_true", help="print the entry table and exit (no writes)")
    ap.add_argument("--force", action="store_true", help="overwrite existing extracted/vendor files")
    args = ap.parse_args(argv)

    pak_path = args.pak.expanduser()
    if not pak_path.is_file():
        print("error: pak not found: %s" % pak_path, file=sys.stderr)
        print("hint: --pak <path to app/local_webcontents/biz/biz.pak>", file=sys.stderr)
        return 1

    data = pak_path.read_bytes()
    pak_sha = sha256_bytes(data)

    try:
        entries = read_entries(data)
    except ValueError as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 1

    if args.list:
        return cmd_list(entries, pak_path, pak_sha)

    gz = sum(1 for e in entries if e.encoding == "gzip")
    raw = sum(1 for e in entries if e.encoding == "raw")
    bad = sum(1 for e in entries if e.encoding == "gzip-error")

    out_dir = args.out.expanduser()
    written, skipped = extract_all(entries, out_dir, args.force)

    cands, winner = find_sdk(entries)
    vendor_sha = sha256_bytes(winner.payload)

    sdk_out = args.sdk_out.expanduser()
    action = write_vendor(winner, sdk_out, args.force)

    prov_path = args.provenance_out.expanduser() if args.provenance_out else sdk_out.with_name("PROVENANCE.md")
    prov_path.parent.mkdir(parents=True, exist_ok=True)
    prov = provenance_md(
        winner=winner,
        cands=cands,
        pak_path=pak_path,
        pak_size=len(data),
        pak_sha=pak_sha,
        vendor_path=sdk_out,
        vendor_sha=vendor_sha,
        entry_count=len(entries),
    )
    if not prov_path.exists() or prov_path.read_text(encoding="utf-8") != prov or args.force:
        prov_path.write_text(prov, encoding="utf-8", newline="\n")

    print("pak            : %s" % pak_path)
    print("pak sha256     : %s" % pak_sha)
    print("pak bytes      : %d" % len(data))
    print("entries        : %d (gzip=%d raw=%d gzip-error=%d)" % (len(entries), gz, raw, bad))
    print("extracted to   : %s (written=%d skipped=%d)" % (out_dir, written, skipped))
    print("candidates     : %s" % ", ".join("%s(%dB)" % (c.name, len(c.payload)) for c in cands))
    print("sdk entry      : index=%d id=%d name=%s" % (winner.index, winner.entry_id, winner.name))
    print("sdk bytes      : %d (%s)" % (len(winner.payload), winner.encoding))
    print("sdk sha256     : %s" % vendor_sha)
    print("vendor         : %s (%s)" % (sdk_out, action))
    print("provenance     : %s" % prov_path)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except KeyboardInterrupt:
        sys.exit(130)
    except BrokenPipeError:
        # `--list | head` closed the pipe: not an error.
        try:
            sys.stdout.close()
        except Exception:
            pass
        os._exit(0)
