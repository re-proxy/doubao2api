"""Tests for the passport body transform (obfuscation + mix_mode)."""

import unittest

from doubao_client import passport_mix as pm


class ObfuscateTest(unittest.TestCase):
    def test_ascii_digits(self):
        # '1' is 0x31; 0x31 ^ 5 = 0x34 -> "34"
        self.assertEqual(pm.obfuscate("1"), "34")

    def test_xor_is_five(self):
        for ch in "0123456789":
            expected = format(ord(ch) ^ 5, "x")
            self.assertEqual(pm.obfuscate(ch), expected)

    def test_hex_is_lowercase(self):
        self.assertEqual(pm.obfuscate("A"), format(ord("A") ^ 5, "x"))

    def test_roundtrip(self):
        for value in ("13800138000", "123456", "+86 13800138000", "中国"):
            self.assertEqual(pm.deobfuscate(pm.obfuscate(value)), value)

    def test_empty(self):
        self.assertEqual(pm.obfuscate(""), "")

    def test_int_accepted(self):
        self.assertEqual(pm.obfuscate(7), pm.obfuscate("7"))


class MixTest(unittest.TestCase):
    def test_send_code_body_shape(self):
        body = pm.send_code_body("13800138000")
        self.assertEqual(set(body), {"mobile", "type", "mix_mode", "fixed_mix_mode"})
        # the client ORs 1 per matched key, so the value is 1, not a bitmask sum
        self.assertEqual(body["mix_mode"], 1)
        self.assertEqual(body["fixed_mix_mode"], 1)
        self.assertEqual(pm.deobfuscate(body["mobile"]), "13800138000")
        self.assertEqual(pm.deobfuscate(body["type"]), "7")

    def test_missing_key_clears_its_bit(self):
        body = pm.mix({"mobile": "1"}, ("mobile", "code"))
        self.assertEqual(body["mix_mode"], 1)         # only mobile matched
        self.assertEqual(pm.deobfuscate(body["mobile"]), "1")
        self.assertNotIn("code", body)

    def test_login_body_includes_code(self):
        body = pm.sms_login_body("13800138000", "123456")
        self.assertEqual(body["mix_mode"], 1)         # still 1, per `n |= 1`
        self.assertEqual(pm.deobfuscate(body["code"]), "123456")

    def test_original_numbers_are_untouched(self):
        body = pm.send_code_body("13800138000", 7)
        # only mix metadata is added; no stray keys
        self.assertEqual(sorted(body), ["fixed_mix_mode", "mix_mode", "mobile", "type"])


if __name__ == "__main__":
    unittest.main()
