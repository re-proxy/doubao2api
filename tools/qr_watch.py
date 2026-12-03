"""Watch-mode QR login: keeps a *fresh* scannable QR on disk until you scan it.

The ticket lives ~60 s, which is too short to fetch-then-scan by hand, so this
loop re-issues the QR before it expires, writes it to `login_qr.png` every time,
and saves the session as soon as the phone confirms.

Important: once the phone has *scanned* a ticket, that ticket is frozen — the
confirmation happens a few seconds later on the phone, and rotating the QR in
that window would silently throw the login away.

    python tools/qr_watch.py                 # run until login or --minutes (default 30)
    python tools/qr_watch.py --once          # just fetch one QR and exit (smoke test)

Progress is appended to `login_state.log` (settable with --log) so the state can
be inspected even when stdout is buffered. No cookie value is ever printed.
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
    ap.add_argument("--log", default=str(ROOT / "login_state.log"))
    ap.add_argument("--session", default=str(ROOT / ".doubao_session.json"))
    args = ap.parse_args()

    log_path = Path(args.log)

    def log(msg: str) -> None:
        line = "[%s] %s" % (time.strftime("%H:%M:%S"), msg)
        print(line, flush=True)
        try:
            with log_path.open("a", encoding="utf-8") as fh:
                fh.write(line + "\n")
        except Exception:
            pass

    session = Session.load(args.session)
    login = QRLogin(session)
    out = Path(args.out)
    deadline = time.time() + args.minutes * 60

    qr = None
    expires_at = 0.0
    seen_scanned = False
    issued = 0
    log("watcher start (session has %d cookies, logged_in=%s)"
        % (len(session.cookies), session.has_login()))

    while time.time() < deadline:
        # -- (re)issue only when it is actually stale and nobody is scanning ---
        # Keep ~18s of headroom so whatever the user opens still has time left
        # to be scanned *and* confirmed; once scanned, the ticket is frozen.
        need_new = qr is None or (not seen_scanned and time.time() > expires_at - 18)
        if need_new:
            try:
                qr = login.create()
            except AuthError as e:
                log("create failed: %s" % e)
                time.sleep(5)
                continue
            issued += 1
            seen_scanned = False
            expires_at = time.time() + float(qr.get("expires_in") or 55)
            out.write_bytes(qr["qr_png"])
            log("QR #%d -> %s (%s, valid ~%ss)"
                % (issued, out.name, png_dims(qr["qr_png"]), qr.get("expires_in")))
            if args.once:
                return 0

        try:
            res = login.poll(qr["ticket"])
        except AuthError as e:
            log("poll error: %s" % e)
            time.sleep(2)
            continue

        status = res.get("status", "pending")
        message = res.get("message", "")

        if status == "scanned" and not seen_scanned:
            seen_scanned = True          # freeze this ticket: the phone is confirming
            log("scanned by phone -> holding QR #%d, confirm in the app now" % issued)

        if status == "confirmed":
            cookies = res.get("cookies") or {}
            session.cookies.update(cookies)
            saved = session.save(args.session)
            log("LOGIN OK — %d cookies (sessionid %s)"
                % (len(cookies), "present" if cookies.get("sessionid") else "MISSING"))
            log("saved -> %s" % saved)
            print("\nnext: python tools\\resume_check.py --write", flush=True)
            return 0

        if status == "expired":
            log("ticket expired%s -> issuing a new QR"
                % (" after scan" if seen_scanned else ""))
            qr = None
            continue

        if status == "failed":
            log("failed: %s" % message)
            qr = None
            time.sleep(3)
            continue

        time.sleep(2)

    log("timed out after %.0f minutes without a confirmed scan" % args.minutes)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
