"""Failure modes must be actionable: the right diagnosis, not just an error.

The dangerous case is that a stale signature SDK and a burst rate limit both
surface as upstream 710022002 — one needs a rebuild, the other needs patience.
These tests pin down the distinction and the shapes callers receive.
"""

import unittest

from doubao_client.client import (DoubaoClient, DoubaoError, NotLoggedIn,
                                  RiskControl, SignerBroken)
from doubao_client.session import Session


def client(**state) -> DoubaoClient:
    c = DoubaoClient(Session(), sign_mode="none")
    for k, v in state.items():
        setattr(c, k, v)
    return c


class HintTest(unittest.TestCase):
    def test_first_request_is_suspected_stale_sdk(self):
        c = client(_total=1, _last_success=0.0)
        hint = c._risk_control_hint()
        self.assertIn("stale signing SDK", hint)
        self.assertIn("fetch_sdk.py --check", hint)

    def test_burst_after_recent_success(self):
        import time
        c = client(_total=12, _last_success=time.time() - 5)
        hint = c._risk_control_hint()
        self.assertIn("burst limit", hint)
        self.assertIn("DOUBAO_MIN_INTERVAL", hint)

    def test_long_idle_is_suspected_stale_sdk(self):
        import time
        c = client(_total=5, _last_success=time.time() - 3600)
        self.assertIn("stale signing SDK", c._risk_control_hint())


class PayloadTest(unittest.TestCase):
    def test_error_serialises_hint(self):
        e = RiskControl("blocked", code=710022002, hint="wait")
        d = e.as_dict()
        self.assertEqual(d["type"], "risk_control")
        self.assertEqual(d["code"], 710022002)
        self.assertEqual(d["hint"], "wait")
        self.assertEqual(d["message"], "blocked")

    def test_not_logged_in_has_default_hint(self):
        e = NotLoggedIn()
        self.assertEqual(e.kind, "not_logged_in")
        self.assertIn("/login", e.hint)

    def test_signer_broken_points_at_doctor(self):
        e = SignerBroken("sidecar died")
        self.assertEqual(e.kind, "signer_broken")
        self.assertIn("doctor", e.hint)

    def test_base_error_is_plain(self):
        e = DoubaoError("boom")
        self.assertEqual(e.as_dict(), {"type": "error", "code": 0,
                                       "message": "boom", "hint": ""})


class DiagnoseTest(unittest.TestCase):
    def test_diagnose_reports_checks_without_raising(self):
        c = client()
        report = c.diagnose(live=False)
        names = [x["check"] for x in report["checks"]]
        self.assertIn("session", names)
        self.assertIn("sdk", names)
        self.assertIn("signing", names)
        for check in report["checks"]:
            self.assertIsInstance(check["ok"], bool)
            if not check["ok"]:
                self.assertTrue(check["fix"], "a failing check must say how to fix it")


if __name__ == "__main__":
    unittest.main()
