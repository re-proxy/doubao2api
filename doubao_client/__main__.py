"""CLI: ``python -m doubao_client <command>``."""

from __future__ import annotations

import argparse
import json
import os
import sys

from .session import Session


def _login_paired(args: argparse.Namespace, session: "Session") -> int:
    """Print a URL, wait for a browser somewhere to post the session back.

    This is the A+B flow that works across machines: start it inside the Docker
    container, open the printed URL in your own browser, log in there, and the
    session lands in the server's session file automatically.
    """
    import time

    from .pairing import STORE

    ticket = STORE.issue(note="cli --pair")
    base = os.environ.get("DOUBAO_PUBLIC_URL", "http://127.0.0.1:9090").rstrip("/")
    print("在浏览器里打开这个地址完成登录：")
    print("  %s/login/browser?token=%s" % (base, ticket.token))
    print("\n有效期 %d 分钟。等待回传…" % int(ticket.ttl))
    print("（提示：设置 DOUBAO_PUBLIC_URL 指向容器对外地址，"
          "例如 https://doubao.example.com）")

    deadline = time.time() + args.timeout
    seen = False
    while time.time() < deadline:
        current = STORE.get(ticket.token)
        if current and current.state == "collected":
            session.cookies.update(current.cookies)
            if current.device_id:
                session.device_id = current.device_id
            elif current.cookies.get("passport_web_did"):
                session.device_id = current.cookies["passport_web_did"]
            path = session.save(args.session)
            print("\n收到 %d 个 cookie，已保存到 %s (logged_in=%s)"
                  % (len(current.cookies), path, session.has_login()))
            return 0
        if not seen:
            print(".", end="", flush=True)
            seen = True
        else:
            print(".", end="", flush=True)
        time.sleep(2)
    print("\n超时，没有收到回传。")
    print("  确认你在浏览器里完成了登录并点了「提交登录」。")
    return 1


def _cmd_login(args: argparse.Namespace) -> int:
    from . import auth

    session = Session.load(args.session)

    if getattr(args, "import_blob", ""):
        from .pairing import read_blob

        try:
            cookies, device_id, token = read_blob(args.import_blob)
        except ValueError as e:
            print("无法解析这段内容：%s" % e)
            print("  请确认完整复制了「离线转移」框里的整段内容。")
            return 1
        session.cookies.update(cookies)
        if device_id:
            session.device_id = device_id
        elif cookies.get("passport_web_did"):
            session.device_id = cookies["passport_web_did"]
        path = session.save(args.session)
        print("已导入 %d 个 cookie -> %s (logged_in=%s)"
              % (len(cookies), path, session.has_login()))
        if token:
            print("  （来自一次浏览器登录，token %s…）" % token[:12])
        return 0

    if getattr(args, "pair", False):
        return _login_paired(args, session)

    if getattr(args, "browser", False):
        from .browser_login import (BrowserLoginError, detect_channel,
                                    login_with_browser)

        # prefer an already-installed Chromium: no download, and the same engine
        # family the desktop client embeds
        channel = getattr(args, "channel", "") or detect_channel()
        which = channel or "playwright 自带 Chromium"
        print("正在启动浏览器（%s%s）…" % (which, "，无头" if args.headless else ""))
        try:
            result = login_with_browser(
                headless=args.headless, timeout_s=args.timeout, channel=channel,
                on_ready=lambda url: print(
                    "  窗口已打开：%s\n"
                    "  请在窗口里完成手机号 + 验证码登录，完成后会自动继续。\n"
                    "  （若提示风控，说明该浏览器被识别为自动化；"
                    "改用 --pair 让你自己的浏览器来做）" % url),
            )
        except BrowserLoginError as e:
            print("browser login failed: %s" % e)
            if e.hint:
                print("  -> %s" % e.hint)
            return 1
        session.cookies.update(result.cookies)
        if result.device_id:
            session.device_id = result.device_id
        path = session.save(args.session)
        print("login ok in %.1fs, %d cookies saved to %s (logged_in=%s)"
              % (result.elapsed_s, len(result.cookies), path, session.has_login()))
        return 0

    if args.sms:
        from .sms_login import LoginError, SmsLogin

        flow = SmsLogin(session)
        try:
            out = flow.start(args.sms, existing_account=not args.new_account)
        except LoginError as e:
            print("cannot send the SMS: %s" % e)
            if e.hint:
                print("  -> %s" % e.hint)
            return 1
        if out["stage"] == "captcha":
            print("需要滑块验证：%s" % out.get("message", ""))
            print("  滑块页面还没接这个流程，改用 Cookie 导入更快：")
            print("  python -m doubao_client login --cookie-file curl.txt")
            return 2
        print("%s" % (out.get("message") or "验证码已发送"))
        code = args.code or input("短信验证码: ").strip()
        try:
            session = flow.submit(args.sms, code)
        except LoginError as e:
            print("login failed: %s" % e)
            if e.hint:
                print("  -> %s" % e.hint)
            return 1
        path = session.save(args.session)
        print("login ok, %d cookies saved to %s" % (len(session.cookies), path))
        return 0
    if args.curl:
        session = auth.import_cookies(session, curl=args.curl)
        session.save(args.session)
        print("imported %d cookies from cURL -> %s (logged_in=%s)"
              % (len(session.cookies), args.session, session.has_login()))
        return 0
    if args.cookies:
        session = auth.import_cookies(session, cookie_string=args.cookies)
        session.save(args.session)
        print("imported %d cookies -> %s (logged_in=%s)"
              % (len(session.cookies), args.session, session.has_login()))
        return 0
    if args.cookie_file:
        session = auth.import_cookies(session, cookie_file=args.cookie_file,
                                      netscape=args.netscape)
        session.save(args.session)
        print("imported %d cookies -> %s (logged_in=%s)"
              % (len(session.cookies), args.session, session.has_login()))
        return 0

    def on_qr(png: bytes, url: str) -> None:
        path = os.path.join(os.path.dirname(os.path.abspath(args.session)), "doubao_qr.png")
        with open(path, "wb") as fh:
            fh.write(png)
        print("QR code saved to: %s" % path)
        if url:
            print("QR url: %s" % url)
        print("Scan it with the Doubao mobile app, then wait here...")

    session = auth.login_with_qr(session, on_qr=on_qr, timeout=args.timeout)
    session.save(args.session)
    print("login ok, %d cookies saved to %s" % (len(session.cookies), args.session))
    return 0


def _cmd_status(args: argparse.Namespace) -> int:
    from .client import DoubaoClient

    cli = DoubaoClient(Session.load(args.session))
    print(json.dumps(cli.health(), ensure_ascii=False, indent=2))
    return 0


def _cmd_chat(args: argparse.Namespace) -> int:
    from .client import DoubaoClient

    cli = DoubaoClient(Session.load(args.session))
    need = {"quick": 0, "think": 1, "expert": 3}[args.mode]
    if not args.stream:
        result = cli.chat(args.prompt, need_deep_think=need)
        if result.thinking:
            print("--- thinking ---\n%s\n--- answer ---" % result.thinking)
        print(result.text)
        return 0
    for ev in cli.chat_stream(args.prompt, need_deep_think=need):
        if ev.think:
            sys.stdout.write("\033[2m%s\033[0m" % ev.think)
        if ev.text:
            sys.stdout.write(ev.text)
        sys.stdout.flush()
    print()
    return 0


def _cmd_harden(args: argparse.Namespace) -> int:
    """Tighten the session file's permissions (needs a normal, non-sandboxed shell)."""
    from pathlib import Path

    from .session import restrict_to_current_user

    path = Path(args.session)
    if not path.exists():
        print("no session file at %s — nothing to protect" % path)
        return 0
    if restrict_to_current_user(path):
        print("ok: %s now restricted to the current account" % path)
        return 0
    print("could not change permissions on %s" % path)
    print("run this in a normal (non-sandboxed) terminal instead:")
    print('  icacls "%s" /inheritance:r /grant:r "%%USERNAME%%:F"' % path)
    return 1


def _cmd_doctor(args: argparse.Namespace) -> int:
    """Check every dependency and print what to do about the broken one."""
    from .client import DoubaoClient

    cli = DoubaoClient(Session.load(args.session))
    try:
        report = cli.diagnose(live=args.live)
    finally:
        cli.close()

    print("doubao2api-client doctor\n")
    for c in report["checks"]:
        mark = "OK  " if c["ok"] else "FAIL"
        print("  [%s] %-9s %s" % (mark, c["check"], c["detail"]))
        if not c["ok"] and c["fix"]:
            print("           -> %s" % c["fix"])
    print()
    if report["ok"]:
        print("all checks passed")
        if not args.live:
            print("add --live to send one real request (costs a request against the rate limit)")
        return 0
    print("something is broken; fix the FAIL lines above, then re-run this command")
    return 1


def _cmd_serve(args: argparse.Namespace) -> int:
    from .server import serve

    serve(args.host, args.port)
    return 0


def _cmd_sign(args: argparse.Namespace) -> int:
    """Prove the signing sidecar works without touching the chat endpoint."""
    from .signer import Signer

    with Signer() as signer:
        sig = signer.sign("/samantha/chat/completion?aid=497858&device_platform=web",
                          body="{}", method="POST", ttwid=args.ttwid)
    print(json.dumps(sig.headers, ensure_ascii=False, indent=2))
    if not any(k.lower() == "x-bogus" for k in sig.headers):
        print("ERROR: no X-Bogus in the signature", file=sys.stderr)
        return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="doubao_client", description="doubao2api-client")
    p.add_argument("--session", default=os.environ.get("DOUBAO_SESSION_FILE", ".doubao_session.json"))
    sub = p.add_subparsers(dest="cmd", required=True)

    pl = sub.add_parser("login", help="QR login (headless) or import cookies")
    pl.add_argument("--sms", default="", help="phone number: log in with an SMS code")
    pl.add_argument("--code", default="", help="SMS code (prompted for when omitted)")
    pl.add_argument("--new-account", action="store_true",
                    help="use the sign-up flow (type 34) instead of login (type 7)")
    pl.add_argument("--cookies", default="", help="cookie header string: a=1; b=2 (or a cURL command)")
    pl.add_argument("--curl", default="", help="a pasted `curl ...` command (Copy as cURL)")
    pl.add_argument("--cookie-file", default="", help="json dict/list, Netscape cookies.txt, or a saved cURL command")
    pl.add_argument("--netscape", action="store_true", help="parse --cookie-file as Netscape cookies.txt")
    pl.add_argument("--browser", action="store_true",
                    help="log in with a real Chromium window (Playwright); "
                         "the same engine the desktop client embeds")
    pl.add_argument("--headless", action="store_true",
                    help="with --browser: run without a window (may be refused by risk control)")
    pl.add_argument("--channel", default="",
                    help="with --browser: use an installed browser instead of the "
                         "bundled one (chrome / msedge); auto-detected by default")
    pl.add_argument("--pair", action="store_true",
                    help="print a URL to open in your own browser, then wait for it to "
                         "post the session back (A+B: works across machines)")
    pl.add_argument("--import-blob", default="",
                    help="import a session pasted from the browser page's offline "
                         "transfer box (no network needed between the two machines)")
    pl.add_argument("--timeout", type=float, default=180.0)
    pl.set_defaults(func=_cmd_login)

    ps = sub.add_parser("status", help="probe the session against the API")
    ps.set_defaults(func=_cmd_status)

    pc = sub.add_parser("chat", help="one-shot chat")
    pc.add_argument("prompt")
    pc.add_argument("--mode", choices=("quick", "think", "expert"), default="quick")
    pc.add_argument("--stream", action="store_true")
    pc.set_defaults(func=_cmd_chat)

    pv = sub.add_parser("serve", help="start the OpenAI-compatible server")
    pv.add_argument("--host", default=os.environ.get("DOUBAO_HOST", "127.0.0.1"))
    pv.add_argument("--port", type=int, default=int(os.environ.get("DOUBAO_PORT", "9090")))
    pv.set_defaults(func=_cmd_serve)

    pg = sub.add_parser("sign", help="check the signing sidecar (debug)")
    pg.add_argument("--ttwid", default="1%7Ctest")
    pg.set_defaults(func=_cmd_sign)

    ph = sub.add_parser("harden", help="restrict the session file to your account")
    ph.set_defaults(func=_cmd_harden)

    pd = sub.add_parser("doctor", help="check SDK / signing / session and say what to fix")
    pd.add_argument("--live", action="store_true", help="also send one real request")
    pd.set_defaults(func=_cmd_doctor)

    args = p.parse_args(argv)
    return int(args.func(args) or 0)


if __name__ == "__main__":
    raise SystemExit(main())
