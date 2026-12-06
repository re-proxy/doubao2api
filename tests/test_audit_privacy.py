"""Tests for the privacy audit helpers (no git access needed)."""

import unittest

from tools import audit_privacy as ap


class FixtureDetectionTest(unittest.TestCase):
    def test_test_tree_is_always_fixture(self):
        self.assertTrue(ap.is_fixture("tests/test_auth_import.py",
                                      "sessionid=abc123def456"))

    def test_known_fake_values(self):
        self.assertTrue(ap.is_fixture("doubao_client/x.py", "sessionid=deadbeef1234"))
        self.assertTrue(ap.is_fixture("doubao_client/x.py", "token=0123456789abcdef"))

    def test_repeated_hex_is_fixture(self):
        # the obfuscation of "0000" repeats a short hex unit
        self.assertTrue(ap.is_fixture("docs/x.md", "sessionid=353535353535"))
        self.assertTrue(ap.is_fixture("docs/x.md", "sessionid=34363436"))

    def test_realistic_value_is_not_fixture(self):
        # a plausible random session id: mixed, not repeated, not a known fake
        self.assertFalse(ap.is_fixture("doubao_client/x.py",
                                       "sessionid=3f8a91c27b4e5d6079ab12cd34ef5678"))

    def test_short_values_are_not_fixtures(self):
        self.assertFalse(ap.is_fixture("doubao_client/x.py", "sessionid=abc"))


class PlaceholderTest(unittest.TestCase):
    def test_example_numbers_are_known(self):
        for number in ("13800000000", "13800138000", "13812345678"):
            self.assertIn(number, ap.PLACEHOLDER_PHONES)

    def test_a_different_number_is_not_a_placeholder(self):
        self.assertNotIn("19212345678", ap.PLACEHOLDER_PHONES)


if __name__ == "__main__":
    unittest.main()
