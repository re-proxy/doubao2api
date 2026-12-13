"""Cookie import must accept what real browsers and extensions actually export.

The formats differ a lot, and until now only three were handled. Each case below is
a real shape copied from a tool people use:

  * DevTools Network > Request Headers > Cookie          "a=1; b=2"
  * DevTools Application > Copy all as JSON             [{"name":..,"value":..,..}]
  * EditThisCookie / Cookie-Editor export               same JSON array, with flags
  * Puppeteer / Playwright storageState                 {"cookies":[...]}
  * "Get cookies.txt LOCALLY"                           Netscape, 7 tab columns
  * a few extensions' plain list                        "name<TAB>value"
  * Copy as cURL                                        curl ... -H "Cookie: ..."
  * document.cookie                                     "a=1; b=2"
"""

import unittest

from doubao_client.auth import AuthError, import_cookies
from doubao_client.session import Session

HEADER = "sessionid=AAA; ttwid=BBB; i18next=zh"

JSON_ARRAY = """[
  {"name":"sessionid","value":"AAA","domain":".doubao.com","path":"/",
   "secure":true,"httpOnly":true,"sameSite":"no_restriction",
   "expirationDate":1796488131},
  {"name":"ttwid","value":"BBB","domain":".doubao.com","path":"/",
   "secure":true,"httpOnly":true,"sameSite":"no_restriction"}
]"""

JSON_STORAGE_STATE = """{
  "cookies": [
    {"name":"sessionid","value":"AAA","domain":".doubao.com","path":"/"},
    {"name":"uid_tt","value":"CCC","domain":".doubao.com","path":"/"}
  ],
  "origins": []
}"""

JSON_MAP = '{"sessionid":"AAA","ttwid":"BBB"}'

NETSCAPE = (
    "# Netscape HTTP Cookie File\n"
    "# https://curl.se/docs/http-cookies.html\n"
    "#HttpOnly_.doubao.com\tTRUE\t/\tTRUE\t1796488131\tsessionid\tAAA\n"
    ".doubao.com\tTRUE\t/\tTRUE\t1796488131\tttwid\tBBB\n"
)

TABBED = "sessionid\tAAA\nttwid\tBBB"

CURL = (
    'curl "https://www.doubao.com/chat/" \\\n'
    '  -H "Cookie: sessionid=AAA; ttwid=BBB" \\\n'
    '  -H "User-Agent: Mozilla/5.0"'
)


class FormatTest(unittest.TestCase):
    def parse(self, **kw) -> Session:
        return import_cookies(Session(), **kw)

    def test_header_string(self):
        s = self.parse(cookie_string=HEADER)
        self.assertEqual(s.cookies["sessionid"], "AAA")
        self.assertEqual(s.cookies["i18next"], "zh")
        self.assertEqual(len(s.cookies), 3)

    def test_header_with_prefix(self):
        s = self.parse(cookie_string="Cookie: sessionid=AAA; ttwid=BBB")
        self.assertEqual(s.cookies["sessionid"], "AAA")

    def test_json_array_editthiscookie(self):
        s = self.parse(cookie_string=JSON_ARRAY)
        self.assertEqual(s.cookies["sessionid"], "AAA")
        self.assertEqual(s.cookies["ttwid"], "BBB")

    def test_json_storage_state(self):
        s = self.parse(cookie_string=JSON_STORAGE_STATE)
        self.assertEqual(s.cookies["sessionid"], "AAA")
        self.assertEqual(s.cookies["uid_tt"], "CCC")

    def test_json_plain_map(self):
        s = self.parse(cookie_string=JSON_MAP)
        self.assertEqual(s.cookies["sessionid"], "AAA")

    def test_netscape_inline(self):
        s = self.parse(cookie_string=NETSCAPE)
        self.assertEqual(s.cookies["sessionid"], "AAA")
        self.assertEqual(s.cookies["ttwid"], "BBB")

    def test_netscape_from_file(self):
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "cookies.txt"
            p.write_text(NETSCAPE, encoding="utf-8")
            s = self.parse(cookie_file=str(p))
        self.assertEqual(s.cookies["sessionid"], "AAA")

    def test_tabbed_pairs(self):
        s = self.parse(cookie_string=TABBED)
        self.assertEqual(s.cookies["sessionid"], "AAA")
        self.assertEqual(s.cookies["ttwid"], "BBB")

    def test_curl(self):
        s = self.parse(cookie_string=CURL)
        self.assertEqual(s.cookies["sessionid"], "AAA")

    def test_json_without_cookies_raises(self):
        with self.assertRaises(AuthError):
            self.parse(cookie_string='[{"foo":"bar"}]')

    def test_tabbed_does_not_eat_netscape(self):
        # Netscape has 7 columns; the tabbed parser must not grab it first
        s = self.parse(cookie_string=NETSCAPE)
        self.assertEqual(len(s.cookies), 2)
        self.assertNotIn("TRUE", s.cookies)

    def test_values_keep_special_characters(self):
        s = self.parse(cookie_string="ttwid=1%7Cabc%3D%3D; x=a=b")
        self.assertEqual(s.cookies["ttwid"], "1%7Cabc%3D%3D")
        self.assertEqual(s.cookies["x"], "a=b")


if __name__ == "__main__":
    unittest.main()
