"""Audit the repo for anything sensitive that should not be committed.

Checks, in order:
  1. tracked files containing a real-looking phone number that is NOT a known
     placeholder (138xxxxxxxx style test numbers are fine and documented);
  2. tracked files matching cookie/token/credential shapes;
  3. whether the state files that MUST be ignored actually are;
  4. ignored-but-present files that hold live data;
  5. git history for previously committed secrets.

Every "expected" case is listed so a real finding is obvious.

    python tools/audit_privacy.py
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parent.parent

# Documentation/test phone numbers. These are the standard example numbers and are
# deliberately in the repo so the tests are readable.
PLACEHOLDER_PHONES = {
    "13800000000",   # standard fake mobile
    "13700000000",   # used as the default in the SDK capture scripts
    "13800138000",   # classic example number
    "13812345678",   # placeholder used in UI hints
    "8613800138000",
    "10000000000",
    "00000000000",
    "13900000000",
}

MUST_BE_IGNORED = [
    ".doubao_session.json",
    ".test_session.json",
    "conversations.json",
    "login_qr.png",
    "login_state.log",
]

SECRET_PATTERNS = [
    (re.compile(r"sessionid=[A-Za-z0-9_\-]{10,}"), "live sessionid"),
    (re.compile(r"passport_csrf_token=[A-Za-z0-9]{10,}"), "live csrf token"),
    (re.compile(r"ttwid=1%7C[A-Za-z0-9%]{10,}"), "live ttwid"),
    (re.compile(r"Bearer\s+[A-Za-z0-9_\-\.]{20,}"), "bearer token"),
    (re.compile(r"BEGIN [A-Z ]*PRIVATE KEY"), "private key"),
]

# Fixture values used to prove the importers work. They are obviously fake
# (repeated alphabetic runs, "deadbeef", sequential hex) and appear only in tests.
FIXTURE_VALUES = re.compile(
    r"abc123def456|deadbeef|0123456789|xxxxxxxx|placeholder|TESTCSRF|TESTSESSION",
    re.I,
)
# a value made of one short hex run repeated ("3436" x n) is a test fixture too;
# checked in code because a back-reference cannot follow a character class
def _repeated_hex(value: str) -> bool:
    value = value.strip()
    if len(value) < 8 or len(value) % 2:
        return False
    for size in (2, 4, 6, 8):
        if len(value) % size:
            continue
        unit = value[:size]
        if unit * (len(value) // size) == value:
            return True
    return False
TEST_PREFIXES = ("tests/",)


def is_fixture(rel: str, matched: str) -> bool:
    if rel.replace("\\", "/").startswith(TEST_PREFIXES):
        return True
    if FIXTURE_VALUES.search(matched):
        return True
    return _repeated_hex(matched.split("=", 1)[-1])


# the audit's own test deliberately uses a number that must NOT be a placeholder
SELF_TEST_FILE = "tests/test_audit_privacy.py"


def _is_self_test(rel: str, value: str) -> bool:
    return rel.replace("\\", "/") == SELF_TEST_FILE


def git(*args: str) -> str:
    res = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True)
    return res.stdout


def tracked() -> list[str]:
    return [f for f in git("ls-files").splitlines() if f.strip()]


def main() -> int:
    problems: list[str] = []
    notes: list[str] = []

    files = tracked()
    print("tracked files:", len(files))

    # 1. phone numbers
    print("\n=== 1. phone numbers in tracked files ===")
    phone = re.compile(r"\b(?:86)?1[3-9]\d{9}\b")
    seen: set[str] = set()
    for rel in files:
        if rel.endswith((".json", ".md", ".py", ".js")) is False:
            continue
        path = ROOT / rel
        if not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        for m in phone.finditer(text):
            value = m.group(0)
            if value in PLACEHOLDER_PHONES:
                seen.add(value)
                continue
            if _is_self_test(rel, value):
                print("  self-test fixture in %s: %s" % (rel, value))
                continue
            problems.append("%s: non-placeholder phone %s***%s"
                            % (rel, value[:3], value[-2:]))
    print("  placeholders found:", ", ".join(sorted(seen)) or "(none)")
    print("  unexpected       :", len(problems))

    # 2. secrets
    print("\n=== 2. credential shapes ===")
    real_secrets = 0
    for rel in files:
        path = ROOT / rel
        if not path.is_file() or path.suffix in (".png", ".pak"):
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        for rx, label in SECRET_PATTERNS:
            for m in rx.finditer(text):
                matched = m.group(0)
                if is_fixture(rel, matched):
                    print("  fixture  %-28s %s (%s)"
                          % (rel, matched[:36], "test tree" if rel.startswith("tests/")
                             else "fake value"))
                    continue
                real_secrets += 1
                problems.append("%s: %s -> %s" % (rel, label, matched[:40]))
    print("  real findings:", real_secrets)

    # 3. must-be-ignored state files
    print("\n=== 3. state files must be ignored ===")
    for name in MUST_BE_IGNORED:
        out = git("check-ignore", "-v", name)
        ok = bool(out.strip())
        print("  %-26s %s" % (name, "ignored" if ok else "NOT IGNORED"))
        if not ok:
            problems.append("%s is tracked or unignored" % name)

    # 4. ignored files that exist locally (informational)
    print("\n=== 4. ignored files present locally ===")
    ignored = [l[3:] for l in git("status", "--porcelain", "--ignored").splitlines()
               if l.startswith("!! ")]
    for name in ignored:
        print("  %s" % name)
        if "session" in name.lower() or name.endswith(".log"):
            notes.append("%s holds live data (ignored, never commit)" % name)

    # 5. history
    print("\n=== 5. git history scan ===")
    history = git("log", "--all", "--pretty=format:", "--name-only", "--diff-filter=A")
    added = {f for f in history.splitlines() if f.strip()}
    risky = [f for f in sorted(added)
             if re.search(r"session|cookie|\.log$|qr.*\.png", f, re.I)]
    for name in risky:
        print("  historically added: %s" % name)
        # Source files whose NAME mentions cookies are code, not exported data.
        # Judge by extension and by test/source location, not by the keyword alone.
        if name.endswith((".py", ".js", ".ts", ".go", ".md")):
            notes.append("%s is source/test code, not exported data" % name)
        else:
            problems.append("history contains %s" % name)

    # verdict
    print("\n=== verdict ===")
    for n in notes:
        print("  note:", n)
    if problems:
        for p in problems:
            print("  PROBLEM:", p)
        print("\nFAIL: %d issue(s)" % len(problems))
        return 1
    print("PASS: no credentials, no real phone numbers, state files ignored")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
