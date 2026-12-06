"""Tests for the diagnostics tracer."""

import json
import shutil
import unittest
from pathlib import Path

from doubao_client import diagnostics as dg

TMP = Path(__file__).resolve().parent / "_tmp_diag"


class TraceTest(unittest.TestCase):
    def setUp(self):
        TMP.mkdir(parents=True, exist_ok=True)
        self.path = TMP / "trace.jsonl"
        if self.path.exists():
            self.path.unlink()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(TMP, ignore_errors=True)

    def test_all_ok(self):
        t = dg.Trace("happy")
        t.step("csrf", True, "token received", length=32)
        t.step("request", True, "200")
        self.assertTrue(t.ok)
        self.assertIsNone(t.first_failure())

    def test_first_failure_is_reported(self):
        t = dg.Trace("bad")
        t.step("csrf", True)
        t.fail("csrf", ValueError("boom"))
        t.step("request", False, "16")
        self.assertFalse(t.ok)
        self.assertEqual(t.first_failure().name, "csrf")
        self.assertIn("boom", t.first_failure().error)

    def test_write_is_jsonl(self):
        t = dg.Trace("one")
        t.step("a", True)
        t.write(self.path)
        t2 = dg.Trace("two")
        t2.fail("b", RuntimeError("x"))
        t2.write(self.path)
        rows = [json.loads(line) for line in
                self.path.read_text(encoding="utf-8").splitlines() if line.strip()]
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["label"], "one")
        self.assertTrue(rows[0]["ok"])
        self.assertFalse(rows[1]["ok"])
        self.assertEqual(rows[1]["first_failure"], "b")

    def test_redact(self):
        self.assertEqual(dg.redact("abc"), "abc")
        long = "x" * 40
        out = dg.redact(long, keep=4)
        self.assertNotIn("x" * 40, out)
        self.assertLess(len(out), 40)

    def test_guard_swallows_and_records(self):
        t = dg.Trace("g")

        def boom():
            raise KeyError("nope")

        self.assertIsNone(dg.guard(t, "dangerous", boom))
        self.assertFalse(t.ok)
        self.assertEqual(t.first_failure().name, "dangerous")

    def test_guard_returns_value(self):
        t = dg.Trace("g2")
        self.assertEqual(dg.guard(t, "fine", lambda: 42), 42)
        self.assertTrue(t.ok)


if __name__ == "__main__":
    unittest.main()
