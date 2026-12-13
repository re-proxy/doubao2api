"""The container is the deployment target, so it is the default.

Doubao's shipped image is node:22-slim with no browser. Anything that assumes a
browser exists is the exception, not the default. These tests pin that:

  * `login` with no flags takes the pair path (no browser import)
  * the browser path refuses cleanly when Playwright is unavailable
  * the page served by /login/browser carries the SAME token the caller issued,
    instead of minting a second one the waiting process would never see
"""

import builtins
import json
import threading
import time
import unittest
import urllib.request

from doubao_client import pairing, server
from doubao_client.session import Session


class DefaultIsContainerPathTest(unittest.TestCase):
    def test_bare_login_routes_to_pair(self):
        """`login` with no flags must hand off to the pair flow, not the browser one."""
        from doubao_client import __main__ as cli

        called: dict[str, bool] = {}

        def fake_pair(args, session):
            called["pair"] = True
            return 0

        original_pair = cli._login_paired
        original_browser = cli.login_with_browser if hasattr(cli, "login_with_browser") else None
        cli._login_paired = fake_pair
        try:
            rc = cli.main(["login", "--pair-host", "127.0.0.1", "--timeout", "1"])
        finally:
            cli._login_paired = original_pair
            if original_browser is not None:
                cli.login_with_browser = original_browser

        self.assertTrue(called.get("pair"), "bare login should take the pair path")
        self.assertEqual(rc, 0)

    def test_pair_module_imports_without_a_browser(self):
        real_import = builtins.__import__

        def guarded(name, *a, **kw):
            if name.split(".")[0] == "playwright":
                raise ImportError("simulated container without a browser")
            return real_import(name, *a, **kw)

        builtins.__import__ = guarded
        try:
            import importlib

            import doubao_client._pair_cmd as pc

            importlib.reload(pc)
            self.assertTrue(hasattr(pc, "_login_paired"))
        finally:
            builtins.__import__ = real_import

    def test_browser_path_refuses_cleanly(self):
        from doubao_client.browser_login import BrowserLoginError, login_with_browser

        real_import = builtins.__import__

        def guarded(name, *a, **kw):
            if name.split(".")[0] == "playwright":
                raise ImportError("no playwright")
            return real_import(name, *a, **kw)

        builtins.__import__ = guarded
        try:
            with self.assertRaises(BrowserLoginError) as ctx:
                login_with_browser(headless=True, timeout_s=1)
            self.assertIn("playwright", str(ctx.exception).lower())
        finally:
            builtins.__import__ = real_import


class TokenReuseTest(unittest.TestCase):
    """The page must carry the caller's token, not a fresh one."""

    @classmethod
    def setUpClass(cls):
        cls.saved = []

        class C:
            session = Session()
            sign_mode = "stub"

            def chat_stream(self, *a, **kw):
                return iter(())

            def chat(self, *a, **kw):
                raise AssertionError("unused")

            def health(self):
                return {}

        cls.client = C()
        cls.client.session.save = lambda *a, **kw: cls.saved.append(True)
        server.STATE["client"] = cls.client
        cls.httpd = server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        cls.httpd.daemon_threads = True
        cls.port = cls.httpd.server_address[1]
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()
        time.sleep(0.2)

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def url(self, path):
        return "http://127.0.0.1:%d%s" % (self.port, path)

    def test_page_carries_the_issued_token(self):
        token = pairing.STORE.issue(note="reuse").token
        with urllib.request.urlopen(
                self.url("/login/browser?token=" + token), timeout=5) as r:
            html = r.read().decode("utf-8")
        self.assertIn(token, html, "the page must use the caller's ticket")
        self.assertNotIn("__TOKEN__", html)
        self.assertNotIn("__OFFLINE__", html)

    def test_offline_flag_is_substituted_not_left_literal(self):
        token = pairing.STORE.issue().token
        with urllib.request.urlopen(
                self.url("/login/browser?token=" + token), timeout=5) as r:
            html = r.read().decode("utf-8")
        self.assertIn("const OFFLINE = 'false' === 'true'", html)

    def test_no_token_issues_a_fresh_one(self):
        with urllib.request.urlopen(self.url("/login/browser"), timeout=5) as r:
            html = r.read().decode("utf-8")
        self.assertNotIn("__TOKEN__", html)
        self.assertIn("const token =", html)

    def test_unknown_token_issues_a_fresh_one(self):
        with urllib.request.urlopen(
                self.url("/login/browser?token=" + "0" * 64), timeout=5) as r:
            html = r.read().decode("utf-8")
        self.assertNotIn("0" * 64, html)


if __name__ == "__main__":
    unittest.main()
