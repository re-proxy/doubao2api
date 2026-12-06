"""Tests for the passport request signature."""

import time
import unittest

from doubao_client import passport_sign as ps


class HmacChainTest(unittest.TestCase):
    def test_length(self):
        self.assertEqual(len(ps.hmac_chain("1796558400", ps.APP_KEY, 32)), 32)

    def test_deterministic(self):
        a = ps.hmac_chain("1796558400", ps.APP_KEY, 32)
        b = ps.hmac_chain("1796558400", ps.APP_KEY, 32)
        self.assertEqual(a, b)

    def test_depends_on_ts_and_key(self):
        base = ps.hmac_chain("1796558400", ps.APP_KEY, 32)
        self.assertNotEqual(base, ps.hmac_chain("1796558401", ps.APP_KEY, 32))
        self.assertNotEqual(base, ps.hmac_chain("1796558400", ps.APP_KEY + "x", 32))


class SignTest(unittest.TestCase):
    def test_fields(self):
        out = ps.sign_path("/passport/send_activation_code/", ts="1796558400")
        self.assertEqual(set(out), {"x-tt-passport-aid-sign", "ts"})
        self.assertEqual(out["ts"], "1796558400")
        # hex digest of a sha256 -> 64 chars
        self.assertEqual(len(out["x-tt-passport-aid-sign"]), 64)
        int(out["x-tt-passport-aid-sign"], 16)   # must parse as hex

    def test_query_string_is_stripped(self):
        a = ps.sign_path("/passport/x/?a=1", ts="1796558400")
        b = ps.sign_path("/passport/x/", ts="1796558400")
        self.assertEqual(a["x-tt-passport-aid-sign"], b["x-tt-passport-aid-sign"])

    def test_different_paths_differ(self):
        a = ps.sign_path("/passport/a/", ts="1796558400")
        b = ps.sign_path("/passport/b/", ts="1796558400")
        self.assertNotEqual(a["x-tt-passport-aid-sign"], b["x-tt-passport-aid-sign"])

    def test_aid_changes_signature(self):
        a = ps.sign_path("/passport/a/", aid=497858, ts="1796558400")
        b = ps.sign_path("/passport/a/", aid=1161, ts="1796558400")
        self.assertNotEqual(a["x-tt-passport-aid-sign"], b["x-tt-passport-aid-sign"])

    def test_default_ts_is_today_noon(self):
        out = ps.sign_path("/passport/a/")
        stamp = int(out["ts"])
        # within a day of now, and on a 12:00 UTC boundary
        self.assertLess(abs(stamp - time.time()), 86400)
        self.assertEqual(stamp % 86400, 43200)


if __name__ == "__main__":
    unittest.main()
