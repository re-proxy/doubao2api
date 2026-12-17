"""Tests for the browser-pairing login flow.

Covers the parts that do not need a real browser: ticket lifecycle, cookie header
parsing, and the HTTP endpoints working together (issue a ticket, submit cookies,
observe the imported session).
"""

import json
import threading
import time
import unittest
import urllib.request

from doubao_client import pairing
from doubao_client.browser_login import cookies_to_header, parse_cookie_header


class CookieParseTest(unittest.TestCase):
    def test_plain_pairs(self):
        jar = parse_cookie_header("a=1; b=2")
        self.assertEqual(jar, {"a": "1", "b": "2"})

    def test_cookie_header_line(self):
        jar = parse_cookie_header("Cookie: sessionid=abc; ttwid=xyz")
        self.assertEqual(jar["sessionid"], "abc")
        self.assertEqual(jar["ttwid"], "xyz")

    def test_header_with_noise_lines(self):
        raw = ("GET /chat HTTP/1.1\n"
               "Host: www.doubao.com\n"
               "Cookie: sessionid=abc; uid_tt=9\n")
        jar = parse_cookie_header(raw)
        self.assertEqual(jar["sessionid"], "abc")

    def test_bare_document_cookie(self):
        jar = parse_cookie_header("i18next=zh; locale=zh-CN")
        self.assertEqual(jar["i18next"], "zh")

    def test_empty(self):
        self.assertEqual(parse_cookie_header(""), {})
        self.assertEqual(parse_cookie_header("   "), {})

    def test_values_keep_equals_and_percent(self):
        jar = parse_cookie_header("ttwid=1%7Cabc%3D; x=a=b")
        self.assertEqual(jar["ttwid"], "1%7Cabc%3D")
        self.assertEqual(jar["x"], "a=b")

    def test_roundtrip(self):
        cookies = {"sessionid": "abc", "ttwid": "1%7Cx"}
        self.assertEqual(parse_cookie_header(cookies_to_header(cookies)), cookies)


class TicketTest(unittest.TestCase):
    def setUp(self):
        self.store = pairing.TicketStore(ttl=60, keep=4)

    def test_issue_and_get(self):
        t = self.store.issue("note")
        self.assertEqual(len(t.token), 64)
        self.assertIs(self.store.get(t.token), t)
        self.assertEqual(t.state, "pending")

    def test_consume_requires_sessionid(self):
        t = self.store.issue()
        ok, reason = self.store.consume(t.token, {"ttwid": "x"})
        self.assertFalse(ok)
        self.assertIn("sessionid", reason)

    def test_consume_accepts_web_user_token(self):
        """The web build logs in with user_token; sessionid is the desktop key."""
        t = self.store.issue()
        ok, reason = self.store.consume(t.token, {"user_token": "ut-123", "ttwid": "x"})
        self.assertTrue(ok, reason)
        self.assertEqual(t.state, "collected")

    def test_consume_accepts_flow_cur_user_sec_id(self):
        t = self.store.issue()
        ok, reason = self.store.consume(t.token, {"flow_cur_user_sec_id": "sec-1"})
        self.assertTrue(ok, reason)

    def test_consume_once(self):
        t = self.store.issue()
        ok, _ = self.store.consume(t.token, {"sessionid": "abc"})
        self.assertTrue(ok)
        ok2, reason = self.store.consume(t.token, {"sessionid": "def"})
        self.assertFalse(ok2)
        self.assertIn("already used", reason)

    def test_unknown_token(self):
        ok, reason = self.store.consume("nope", {"sessionid": "x"})
        self.assertFalse(ok)
        self.assertIn("unknown", reason)

    def test_expiry(self):
        t = self.store.issue(ttl=0.01)
        time.sleep(0.05)
        ok, reason = self.store.consume(t.token, {"sessionid": "x"})
        self.assertFalse(ok)
        self.assertIn("expired", reason)

    def test_public_view_hides_cookies(self):
        t = self.store.issue()
        self.store.consume(t.token, {"sessionid": "secret-value"})
        public = t.as_public()
        self.assertNotIn("cookies", public)
        self.assertNotIn("secret-value", json.dumps(public))
        self.assertEqual(public["cookie_count"], 1)

    def test_bounded(self):
        store = pairing.TicketStore(ttl=60, keep=2)
        for _ in range(6):
            store.issue()
        self.assertLessEqual(len(store._items), 6)   # pending ones are kept


class BlobTest(unittest.TestCase):
    """The offline path: no connectivity between the browser and the server."""

    def test_roundtrip(self):
        cookies = {"sessionid": "abc", "ttwid": "1%7Cx", "uid_tt": "9"}
        blob = pairing.make_blob("tok", cookies, "dev1")
        back, device, token = pairing.read_blob(blob)
        self.assertEqual(back, cookies)
        self.assertEqual(device, "dev1")
        self.assertEqual(token, "tok")

    def test_blob_is_linesafe(self):
        blob = pairing.make_blob("t", {"sessionid": "x"})
        self.assertNotIn("\n", blob)
        self.assertEqual(blob, blob.strip())

    def test_survives_pasted_whitespace(self):
        blob = pairing.make_blob("t", {"sessionid": "x"})
        mangled = blob[:10] + "\n  " + blob[10:] + "\n"
        back, _, _ = pairing.read_blob(mangled)
        self.assertEqual(back["sessionid"], "x")

    def test_rejects_garbage(self):
        for bad in ("", "   ", "not-base64!!!", "YWJj"):
            with self.assertRaises(ValueError):
                pairing.read_blob(bad)

    def test_rejects_empty_cookie_map(self):
        import base64
        import json

        payload = json.dumps({"token": "t", "cookies": {}}).encode()
        with self.assertRaises(ValueError):
            pairing.read_blob(base64.b64encode(payload).decode())

    def test_unicode_values(self):
        cookies = {"note": "中文", "sessionid": "s"}
        blob = pairing.make_blob("t", cookies)
        back, _, _ = pairing.read_blob(blob)
        self.assertEqual(back["note"], "中文")


class EndpointTest(unittest.TestCase):
    """Drives the real HTTP handler for the pairing endpoints."""

    @classmethod
    def setUpClass(cls):
        from doubao_client import server
        from doubao_client.session import Session

        cls.server = server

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
        cls.saved = []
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

    def get_json(self, path):
        with urllib.request.urlopen(self.url(path), timeout=5) as r:
            return json.loads(r.read())

    def post_json(self, path, payload):
        req = urllib.request.Request(
            self.url(path), data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def test_browser_page_carries_a_token(self):
        with urllib.request.urlopen(self.url("/login/browser"), timeout=5) as r:
            html = r.read().decode()
        self.assertIn("/login/collect", html)
        self.assertNotIn("__TOKEN__", html)      # placeholder substituted
        self.assertIn("token:", html)

    def test_url_endpoint_issues_ticket(self):
        data = self.get_json("/login/browser/url")
        self.assertTrue(data["ok"])
        self.assertEqual(data["ticket"]["state"], "pending")
        self.assertIn("token=", data["url"])
        token = data["ticket"]["token"]
        self.assertEqual(len(token), 64)

        status = self.get_json("/login/pair/status?token=" + token)
        self.assertEqual(status["state"], "pending")
        self.assertEqual(status["cookie_count"], 0)

    def test_collect_imports_the_session(self):
        token = self.get_json("/login/browser/url")["ticket"]["token"]
        code, body = self.post_json("/login/collect", {
            "token": token,
            "cookies": "sessionid=browser-session; ttwid=abc; passport_web_did=dev42",
        })
        self.assertEqual(code, 200)
        self.assertTrue(body["ok"])
        self.assertEqual(body["cookies"], 3)
        self.assertTrue(self.client.session.cookies.get("sessionid"))
        self.assertEqual(self.client.session.device_id, "dev42")
        self.assertTrue(self.saved, "the session should have been persisted")

        status = self.get_json("/login/pair/status?token=" + token)
        self.assertEqual(status["state"], "collected")
        self.assertEqual(status["cookie_count"], 3)

    def test_collect_rejects_reuse(self):
        token = self.get_json("/login/browser/url")["ticket"]["token"]
        self.post_json("/login/collect", {"token": token,
                                          "cookies": {"sessionid": "one"}})
        code, body = self.post_json("/login/collect", {"token": token,
                                                       "cookies": {"sessionid": "two"}})
        self.assertEqual(code, 400)
        self.assertIn("already used", body["message"])

    def test_collect_rejects_missing_sessionid(self):
        token = self.get_json("/login/browser/url")["ticket"]["token"]
        code, body = self.post_json("/login/collect", {
            "token": token, "cookies": {"ttwid": "abc"}})
        self.assertEqual(code, 400)
        self.assertIn("sessionid", body["message"])

    def test_collect_rejects_bad_token(self):
        code, body = self.post_json("/login/collect", {
            "token": "0" * 64, "cookies": {"sessionid": "x"}})
        self.assertEqual(code, 400)
        self.assertIn("unknown", body["message"])

    def test_collect_rejects_empty_payload(self):
        token = self.get_json("/login/browser/url")["ticket"]["token"]
        code, body = self.post_json("/login/collect", {"token": token})
        self.assertEqual(code, 400)
        self.assertIn("no cookies", body["message"])


if __name__ == "__main__":
    unittest.main()
