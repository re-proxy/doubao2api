"""Fail if anything that looks like a live credential is about to be committed.

Scans the files staged for commit (or the whole index with --all) for cookie
pairs, bearer tokens, 19-digit device ids and long base64 blobs. Placeholders
like `sessionid=xxx` pass; real values do not.

    python tools/check_secrets.py            # staged files (pre-commit hook)
    python tools/check_secrets.py --all      # everything tracked

Exit code 1 means "do not commit".
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

PATTERNS = [
    (re.compile(r"sessionid=[A-Za-z0-9_\-]{8,}"), "live sessionid cookie"),
    (re.compile(r"sessionid_ss=[A-Za-z0-9_\-]{8,}"), "live sessionid_ss cookie"),
    (re.compile(r"passport_csrf_token=[A-Za-z0-9_\-]{8,}"), "live csrf token"),
    (re.compile(r"ttwid=[0-9A-Za-z%]{12,}"), "live ttwid"),
    (re.compile(r"s_v_web_id=[A-Za-z0-9_\-]{8,}"), "live web id"),
    (re.compile(r"Bearer\s+[A-Za-z0-9_\-\.]{16,}"), "bearer token"),
    (re.compile(r"\b7\d{18}\b"), "19-digit device id"),
    (re.compile(r"[A-Za-z0-9+/]{80,}={0,2}"), "long base64 blob"),
]

# Files that are allowed to contain the words (docs/examples only).
ALLOW_PLACEHOLDER = re.compile(r"xxx|yyy|zzz|example|placeholder|<your|\.\.\.|…", re.I)

# Never scan these even if they somehow got staged.
SKIP_SUFFIX = {".png", ".jpg", ".ico", ".pak", ".exe", ".dll", ".zip", ".lock"}
SKIP_NAME = {"check_secrets.py", "package-lock.json", "pnpm-lock.yaml",
             "yarn.lock", "poetry.lock", "requirements.lock"}
# Test fixtures deliberately contain fake credentials ("sessionid=abc123…") to
# prove the importers work. They are not real, and a scanner cannot tell the
# difference, so the whole tests/ tree is exempt. Keep fixtures obviously fake.
SKIP_PREFIX = ("tests/",)
# Placeholder values used in docs/examples: keep them committable.
PLACEHOLDER = re.compile(r"xxx|yyy|zzz|example|placeholder|<your|\*\*\*", re.I)


def staged_files() -> list[str]:
    out = subprocess.run(["git", "diff", "--cached", "--name-only", "--diff-filter=ACMR"],
                         cwd=ROOT, capture_output=True, text=True)
    return [f for f in out.stdout.splitlines() if f.strip()]


def tracked_files() -> list[str]:
    out = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True)
    return [f for f in out.stdout.splitlines() if f.strip()]


def install_hook() -> int:
    hooks = ROOT / ".git" / "hooks"
    hooks.mkdir(parents=True, exist_ok=True)
    hook = hooks / "pre-commit"
    hook.write_text(
        "#!/bin/sh\n"
        "# refuse commits that carry live credentials (see docs/PRIVACY.md)\n"
        "python \"$(git rev-parse --show-toplevel)/tools/check_secrets.py\" || exit 1\n",
        encoding="utf-8", newline="\n")
    try:
        hook.chmod(0o755)
    except Exception:
        pass
    print("installed pre-commit hook -> %s" % hook)
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--install", action="store_true", help="install the git pre-commit hook")
    args = ap.parse_args()
    if args.install:
        return install_hook()

    files = tracked_files() if args.all else (staged_files() or tracked_files())
    problems: list[str] = []

    for rel in files:
        path = ROOT / rel
        try:
            if not path.is_file():
                continue
        except OSError:
            # a corrupted directory (WinError 1392) must not abort the scan
            continue
        if path.suffix.lower() in SKIP_SUFFIX or path.name in SKIP_NAME:
            continue
        if rel.replace("\\", "/").startswith(SKIP_PREFIX):
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        for lineno, line in enumerate(text.splitlines(), 1):
            if PLACEHOLDER.search(line):
                continue
            # bot_id is a public identifier (same for every user), not a device id
            lowered = line.lower()
            if "bot_id" in lowered and "device_id" not in lowered:
                continue
            for rx, label in PATTERNS:
                if rx.search(line):
                    problems.append("%s:%d  %s  ->  %s" % (rel, lineno, label, line.strip()[:110]))
                    break

    if problems:
        print("refusing to commit: possible credentials found\n")
        for p in problems:
            print("  " + p)
        print("\nIf this is a false positive, add the file to SKIP in tools/check_secrets.py.")
        return 1

    print("secrets check: clean (%d files scanned)" % len(files))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
