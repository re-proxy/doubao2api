"""Browser pairing for the CLI: no browser on the server, ever.

The deployment this targets is a remote container: no Chromium, no public ingress,
and the person logging in is on another machine. So the command binds a listener for
the reachable case and writes a self-contained HTML page for the offline case.
"""

from __future__ import annotations

import argparse
import os


def _login_paired(args: argparse.Namespace, session: "Session") -> int:
    """Pair with a browser that runs somewhere else — and assume it may be offline.

    The realistic deployment: this process runs inside a remote container with no
    browser and no public ingress. The person doing the login sits on a different
    machine. So the flow has to survive three connectivity levels:

      1. reachable      we can bind a listener and the browser can reach it
      2. reachable+url  same, but behind a tunnel/reverse proxy we must be told about
      3. offline        the browser cannot reach us at all

    Nothing here launches a browser: that would need Chromium in the container,
    which is exactly what this design avoids.

    Level 3 is handled by the offline blob. Because the page that generates it must
    come from somewhere, it is printed as a self-contained HTML document the user can
    save and open locally — no server needed on either side.
    """
    import html
    import threading
    import time

    from .pairing import STORE
    from .server import Handler, ThreadingHTTPServer

    # ---- 1. bind a listener for the reachable case ---------------------- #
    host = args.pair_host or "127.0.0.1"
    port = int(args.pair_port or 0)
    httpd = None
    try:
        httpd = ThreadingHTTPServer((host, port), Handler)
        httpd.daemon_threads = True
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        bound = httpd.server_address[1]
    except OSError as e:
        print("无法监听 %s:%s（%s）——将直接走离线转移。" % (host, port, e))
        bound = 0

    # ---- 2. decide which URL to advertise ------------------------------- #
    public = (os.environ.get("DOUBAO_PUBLIC_URL") or "").strip().rstrip("/")
    if public:
        base = public
        print("对外地址（来自 DOUBAO_PUBLIC_URL）：%s" % base)
    elif bound:
        base = "http://%s:%d" % (host, bound)
        print("监听地址：%s" % base)
        print("  如果服务器在容器里、浏览器从外面访问，请设置 DOUBAO_PUBLIC_URL")
        print("  指向真正的对外地址（例如 https://doubao.example.com），然后重跑。")
    else:
        base = ""

    token = STORE.issue(note="cli --pair")

    # ---- 3. print the two entry points ---------------------------------- #
    print()
    if base:
        print("方式一 · 浏览器能访问本服务时，打开这个地址：")
        print("  %s/login/browser?token=%s" % (base, token.token))
    else:
        print("方式一 · 浏览器无法访问本服务，跳过。")

    print()
    print("方式二 · 浏览器完全连不上时（离线）：")
    print("  已把页面写到 %s" % _write_offline_page(token))
    print("  用浏览器打开那个文件，登录后复制页面上生成的文本，")
    print("  然后在服务器上执行：")
    print("    python -m doubao_client login --import-blob \"<粘贴>\"")
    print()
    print("有效期 %d 分钟。" % int(token.ttl / 60))

    # ---- 4. wait for a collected ticket, whichever route was used ------- #
    print("\n等待回传…（Ctrl+C 中止）")
    deadline = time.time() + args.timeout
    try:
        while time.time() < deadline:
            current = STORE.get(token.token)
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
            print(".", end="", flush=True)
            time.sleep(2)
    except KeyboardInterrupt:
        print("\n已中止。")
        return 130
    finally:
        if httpd is not None:
            httpd.shutdown()

    print("\n超时，没有收到回传。")
    print("  若浏览器打不开那个地址，请用「方式二」的离线页面。")
    return 1


def _write_offline_page(ticket) -> str:
    """Write the login page to disk so it can be opened without any server.

    The page normally talks to /login/collect. Offline that is impossible, so the
    written copy is switched to blob-only mode: the import button fills the textarea
    and never calls the network.
    """
    from pathlib import Path

    from .login_browser_page import LOGIN_BROWSER_PAGE

    page = (LOGIN_BROWSER_PAGE
            .replace("__TOKEN__", ticket.token)
            .replace("__EXPIRES__", str(int(ticket.ttl)))
            .replace("__OFFLINE__", "true"))

    target = Path.cwd() / ("doubao-login-%s.html" % ticket.token[:8])
    target.write_text(page, encoding="utf-8")
    return str(target)
