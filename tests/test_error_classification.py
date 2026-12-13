"""An expired session can look like risk control; the body must win.

Measured 2026-12-13 with an 8-day-old cookie jar on /chat/completion:

    no query params      710022004
    minimal params       710022002
    desktop params       710012001  (body: 登录已过期 / login invalid)

Reading only the numeric code led to a wrong "account throttled, waiting will not
help" diagnosis. These tests pin the corrected classifier: when the body says the
session expired, it is NotLoggedIn regardless of which code arrived.
"""

import json
import unittest

from doubao_client.client import DoubaoClient, NotLoggedIn, RiskControl
from doubao_client.session import Session


class ExpiryClassificationTest(unittest.TestCase):
    def setUp(self):
        self.client = DoubaoClient(Session())

    def classify(self, payload) -> Exception:
        return self.client._raise_for(200, json.dumps(payload, ensure_ascii=False))

    def test_plain_expiry_code(self):
        err = self.classify({"code": 710012001, "msg": "登录已过期，请重新登录"})
        self.assertIsInstance(err, NotLoggedIn)

    def test_masked_by_risk_control_code(self):
        err = self.classify({"code": 710022004, "message": "login invalid"})
        self.assertIsInstance(err, NotLoggedIn)

    def test_masked_by_burst_code(self):
        err = self.classify({"code": 710022002, "msg": "登录已过期"})
        self.assertIsInstance(err, NotLoggedIn)

    def test_real_risk_control_stays_risk_control(self):
        err = self.classify({"code": 710022004, "message": "rate limited"})
        self.assertIsInstance(err, RiskControl)

    def test_risk_control_without_expiry_marker(self):
        err = self.classify({"code": 710022001, "message": "blocked"})
        self.assertIsInstance(err, RiskControl)

    def test_expiry_marker_on_an_unrelated_code_is_not_rewritten(self):
        # 710020202 is a body-shape error; an expiry phrase there is not ours to read
        err = self.classify({"code": 710020202, "message": "登录已过期"})
        self.assertNotIsInstance(err, NotLoggedIn)

    def test_all_three_codes_map_to_not_logged_in(self):
        for code in (710022004, 710022002, 710012001):
            err = self.classify({"code": code, "message": "login invalid"})
            self.assertIsInstance(err, NotLoggedIn, "code %s should be expiry" % code)


class AidModeTest(unittest.TestCase):
    """The parameter switch must default to the measured client behaviour."""

    def setUp(self):
        from doubao_client import params

        self.params = params
        self.session = Session()
        self.session.device_id = "dev1"
        self.session.tea_uuid = "tea1"

    def test_desktop_is_default(self):
        import os

        os.environ.pop("DOUBAO_AID_MODE", None)
        p = self.params.common_params(self.session)
        self.assertIn("aid", p)
        self.assertIn("real_aid", p)

    def test_minimal_drops_identity(self):
        import os

        os.environ["DOUBAO_AID_MODE"] = "minimal"
        try:
            p = self.params.common_params(self.session)
        finally:
            os.environ.pop("DOUBAO_AID_MODE", None)
        self.assertNotIn("aid", p)
        self.assertNotIn("real_aid", p)
        self.assertEqual(p["device_id"], "dev1")
        self.assertEqual(p["tea_uuid"], "tea1")


if __name__ == "__main__":
    unittest.main()
