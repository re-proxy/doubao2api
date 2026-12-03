"""Watch-mode QR login: keeps a *fresh* scannable QR on disk until you scan it.

The ticket lives ~60 s, which is too short to fetch-then-scan by hand, so this
loop re-issues the QR before it expires, writes it to `login_qr.png` every time,
and saves the session as soon as the phone confirms.

    python tools/qr_watch.py                 # run until login or --minutes (default 30)
    python tools/qr_watch.py --once          # just fetch one QR and exit (smoke test)

Scan with the Doubao mobile app. Progress is printed; nothing secret is printed.
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

from doubao_client.auth import AuthError, QRLogin  # noqa: E402
from doubao_client.session import Session  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


def png_dims(data: bytes) -> str:
    if data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) > 24:
        return "%dx%d" % (int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big"))
    return "?"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--minutes", type=float, default=30.0, help="give up after N minutes")
    ap.add_argument("--once", action="store_true", help="fetch one QR, print it, exit")
    ap.add_argument("--out", default=str(ROOT / "login_qr.png"))
    ap.add_argument("--session", default=str(ROOT / ".doubao_session.json"))
    args = ap.parse_args()

    session = Session.load(args.session)
    login = QRLogin(session)
    out = Path(args.out)
    deadline = time.time() + args.minutes * 60
    qr = None
    issued_at = 0.0
    attempts = 0

    while time.time() < deadline:
        if qr is None or time.time() - issued_at > max(20.0, qr.get("expires_in", 60) - 12):
            try:
                qr = login.create()
            except AuthError as e:
                print("qr create failed: %s" % e)
                time.sleep(5)
                continue
            issued_at = time.time()
            attempts += 1
            out.write_bytes(qr["qr_png"])
            print("[%s] QR #%d saved -> %s (%s, valid ~%ss)"
                  % (time.strftime("%H:%M:%S"), attempts, out.name,
                     png_dims(qr["qr_png"]), qr.get("expires_in")))
            if args.once:
                return 0

        try:
            res = login.poll(qr["ticket"])
        except AuthError as e:
            print("  poll error: %s" % e)
            time.sleep(2)
            continue

        status = res.get("status", "pending")
        if status == "confirmed":
            cookies = res.get("cookies") or {}
            session.cookies.update(cookies)
            saved = session.save(args.session)
            print("\n✅ login ok — %d cookies (sessionid %s, value not shown)"
                  % (len(cookies), "set" if cookies.get("sessionid") else "MISSING"))
            print("   saved: %s" % saved)
            print("   next : python tools\\resume_check.py --write")
            return 0
        if status == "expired":
            print("  QR expired, issuing a new one")
            qr = None
            continue
        if status == "failed":
            print("  failed: %s" % res.get("message", ""))
            qr = None
            continue
        time.sleep(2)

    print("timed out after %.0f minutes without a scan" % args.minutes)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
