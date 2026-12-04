"""Offline tests for the in-server QR login endpoints (stubbed passport calls)."""

import json
import threading
import time
import unittest
import urllib.request

from doubao_client import server
from doubao_client.session import Session

PNG = (b"\x89PNG\r\n\x1a\n" + b"\x00" * 64)


class FakeQRLogin:
    """Stands in for auth.QRLogin: pending once, then confirmed."""

    def __init__(self, session=None):
        self.session = session or Session()
        self.polls = 0
        self.created = 0

    def create(self):
        self.created += 1
        return {"ticket": "ticket-%d" % self.created, "qr_png": PNG,
                "qr_url": "https://example.invalid/qr", "expires_in": 60}

    def poll(self, ticket):
        self.polls += 1
        if self.polls < 2:
            return {"status": "pending", "message": "waiting for scan", "cookies": {}}
        return {"status": "confirmed", "message": "ok",
                "cookies": {"sessionid": "sess-123", "ttwid": "1%7Cabc"}}


class LoginEndpointTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.stub = server.STATE["client"]
        from doubao_client.client import ChatResult  # noqa: F401

        class C:
            session = Session()
            sign_mode = "stub"

            def chat(self, *a, **kw):
                raise AssertionError("not used")

            def chat_stream(self, *a, **kw):
                return iter(())

            def health(self):
                return {}

        cls.client = C()
        cls.client.session.save = lambda *a, **kw: None  # never touch the real file
        server.STATE["client"] = cls.client
        server._new_qr_login = lambda session=None: FakeQRLogin(session)
        cls.httpd = server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        cls.httpd.daemon_threads = True
        cls.port = cls.httpd.server_address[1]
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()
        time.sleep(0.2)

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        server.QR_STATE.update({"login": None, "ticket": "", "png": b"", "expires": 0.0})

    def url(self, path):
        return "http://127.0.0.1:%d%s" % (self.port, path)

    def test_login_page(self):
        with urllib.request.urlopen(self.url("/login"), timeout=5) as r:
            html = r.read().decode("utf-8")
        # phone + SMS page: the slider widget is loaded from the vendor CDN
        self.assertIn("secsdk-captcha", html)
        self.assertIn("/login/start", html)
        self.assertIn("/login/code", html)

    def test_login_start_returns_challenge(self):
        """The page must be able to reach the challenge endpoint (stubbed here)."""
        fake = {"stage": "captcha", "message": "需要滑块",
                "attempt": {"verify_conf": '{"subtype":"slide"}', "captcha_cdn": "x"}}

        class Flow:
            def start(self, mobile):
                return fake

        server.LOGIN_STATE["flow"] = Flow()
        try:
            req = urllib.request.Request(
                self.url("/login/start"),
                data=json.dumps({"mobile": "10000000000"}).encode(),
                headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=5) as r:
                data = json.loads(r.read())
        finally:
            server.LOGIN_STATE["flow"] = None
        self.assertTrue(data["ok"])
        self.assertEqual(data["stage"], "captcha")
        self.assertIn("verify_conf", data["attempt"])

    def test_qr_image(self):
        with urllib.request.urlopen(self.url("/login/qr?format=png"), timeout=5) as r:
            self.assertEqual(r.headers.get("Content-Type"), "image/png")
            self.assertTrue(r.read().startswith(b"\x89PNG"))

    def test_pending_then_confirmed_adopts_cookies(self):
        with urllib.request.urlopen(self.url("/login/qr"), timeout=5) as r:
            r.read()
        with urllib.request.urlopen(self.url("/login/status"), timeout=5) as r:
            first = json.loads(r.read())
        self.assertEqual(first["status"], "pending")

        with urllib.request.urlopen(self.url("/login/status"), timeout=5) as r:
            second = json.loads(r.read())
        self.assertEqual(second["status"], "confirmed")
        self.assertTrue(second["has_session"])
        self.assertEqual(self.client.session.cookies.get("sessionid"), "sess-123")


if __name__ == "__main__":
    unittest.main()
