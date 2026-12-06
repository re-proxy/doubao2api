"""Run the client's OWN passport SDK in jsdom to send the SMS.

Why this instead of more guessing: `sendCode(mobile)` passes the body through
`encryptParams`, which the SDK injects at request time. Replaying a plaintext
`{mobile, type}` can only ever yield 4 参数错误, because the ciphertext field is
missing. The honest fix is to let the vendor code build the request.

This reuses the same harness as the signer: jsdom + the client's own bundle.
It loads the passport module, calls `sendCode`, and reports what the server said.

    python tools/probe_sdk_send.py --mobile 13800000000 --dry-run
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent.parent
SIGNER = ROOT / "signer"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mobile", default="13800000000")
    ap.add_argument("--dry-run", action="store_true",
                    help="just check that the SDK module can be located and loaded")
    args = ap.parse_args()

    sdk = SIGNER / "vendor" / "webmssdk.js"
    if not sdk.exists():
        print("missing vendor SDK: %s" % sdk)
        print("run: python tools/fetch_sdk.py --version <ver>")
        return 1

    probe = SIGNER / "passport_probe.js"
    if not probe.exists():
        print("passport_probe.js not written yet")
        return 2

    res = subprocess.run(["node", str(probe), "--mobile", args.mobile],
                         cwd=str(SIGNER), capture_output=True, text=True, timeout=120)
    print(res.stdout[-3000:])
    if res.stderr.strip():
        print("stderr:", res.stderr[-1500:])
    return res.returncode


if __name__ == "__main__":
    raise SystemExit(main())
