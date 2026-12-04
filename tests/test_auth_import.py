"""Offline tests for every cookie-import format we accept."""

import json
import shutil
import unittest
from pathlib import Path

from doubao_client.auth import AuthError, import_cookies, looks_like_curl
from doubao_client.session import Session

# The system temp dir is not writable under the DSH sandbox, so keep test
# artefacts inside the repo.
TMP = Path(__file__).resolve().parent / "_tmp"


def write_sample(name: str, text: str) -> Path:
    TMP.mkdir(parents=True, exist_ok=True)
    path = TMP / name
    path.write_text(text, encoding="utf-8")
    return path


CURL = r"""curl 'https://www.doubao.com/samantha/chat/completion?aid=497858' \
  -H 'accept: */*' \
  -H 'cookie: sessionid=abc123def456; ttwid=1%7Cxyz; passport_csrf_token=deadbeef99' \
  -H 'user-agent: Mozilla/5.0' \
  --data-raw '{}'"""

JSON_LIST = json.dumps([
    {"name": "sessionid", "value": "abc123def456", "domain": ".doubao.com"},
    {"name": "ttwid", "value": "1%7Cxyz", "domain": ".doubao.com"},
])

JSON_DICT = json.dumps({"cookies": {"sessionid": "abc123def456"}, "device_id": "7123456789012345678"})

NETSCAPE = """# Netscape HTTP Cookie File
.doubao.com\tTRUE\t/\tTRUE\t1893456000\tsessionid\tabc123def456
.doubao.com\tTRUE\t/\tFALSE\t1893456000\tttwid\t1%7Cxyz
"""


class CookieImportTest(unittest.TestCase):
    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(TMP, ignore_errors=True)

    def test_header_string(self):
        s = import_cookies(Session(), cookie_string="sessionid=abc123def456; ttwid=1%7Cxyz")
        self.assertEqual(s.cookies["sessionid"], "abc123def456")
        self.assertTrue(s.has_login())

    def test_curl_command_autodetect_via_string(self):
        self.assertTrue(looks_like_curl(CURL))
        s = import_cookies(Session(), cookie_string=CURL)
        self.assertEqual(s.cookies["passport_csrf_token"], "deadbeef99")
        self.assertTrue(s.has_login())

    def test_curl_command_via_flag(self):
        s = import_cookies(Session(), curl=CURL)
        self.assertEqual(s.cookies["ttwid"], "1%7Cxyz")
        self.assertTrue(s.has_login())

    def test_curl_file(self):
        p = write_sample("curl.txt", CURL)
        s = import_cookies(Session(), cookie_file=str(p))
        self.assertTrue(s.has_login())

    def test_json_list(self):
        p = write_sample("c.json", JSON_LIST)
        s = import_cookies(Session(), cookie_file=str(p))
        self.assertEqual(s.cookies["sessionid"], "abc123def456")
        self.assertTrue(s.has_login())

    def test_json_dict_keeps_device_identity(self):
        p = write_sample("s.json", JSON_DICT)
        s = import_cookies(Session(), cookie_file=str(p))
        self.assertEqual(s.cookies["sessionid"], "abc123def456")
        self.assertEqual(s.device_id, "7123456789012345678")

    def test_netscape(self):
        p = write_sample("cookies.txt", NETSCAPE)
        s = import_cookies(Session(), cookie_file=str(p), netscape=True)
        self.assertTrue(s.has_login())
        self.assertEqual(s.cookies["ttwid"], "1%7Cxyz")

    def test_empty_raises(self):
        with self.assertRaises(AuthError):
            import_cookies(Session())

    def test_curl_without_cookies_raises(self):
        with self.assertRaises(AuthError):
            import_cookies(Session(), curl="curl 'https://x/' -H 'accept: */*'")


if __name__ == "__main__":
    unittest.main()
