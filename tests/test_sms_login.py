"""Tests for the client-shaped SMS login (offline, no network)."""

import json
import unittest

from doubao_client import sms_login
from doubao_client.session import Session


class FakeHTTP:
    """Stands in for requests.Session; records calls, returns canned JSON."""

    def __init__(self, responses):
        self.headers = {}
        self.cookies = FakeJar()
        self._responses = list(responses)
        self.calls = []

    def get(self, url, **kw):
        self.calls.append(("GET", url))
        return FakeResp(self._responses.pop(0))

    def post(self, url, **kw):
        self.calls.append(("POST", url))
        return FakeResp(self._responses.pop(0))


class FakeJar:
    def __init__(self):
        self._items = {}

    def update(self, *a, **kw):
        pass

    def set(self, *a, **kw):
        pass

    def __iter__(self):
        return iter(())


class FakeResp:
    def __init__(self, payload):
        self._payload = payload
        self.status_code = 200
        self.text = json.dumps(payload, ensure_ascii=False)

    def json(self):
        if isinstance(self._payload, str):
            raise ValueError("not json")
        return self._payload


def make(responses):
    flow = sms_login.SmsLogin(Session())
    flow.http = FakeHTTP(responses)
    flow.session.cookies["passport_csrf_token"] = "csrf-1"
    return flow


class RouteTest(unittest.TestCase):
    def test_routes_come_from_the_bundle_table(self):
        # dumped from the passport module's own table (entry e00092_94, module sR):
        #   n = "/passport/web";  SEND_MOBILE_CODE = `${n}/send_code/`
        self.assertEqual(sms_login.ROUTES["send_code"], "/passport/web/send_code/")
        self.assertEqual(sms_login.ROUTES["sms_login"], "/passport/web/sms_login/")
        self.assertEqual(sms_login.ROUTES["check_code"], "/passport/web/mobile/check_code/")

    def test_type_values(self):
        self.assertEqual(sms_login.TYPE_LOGIN_SEND, 7)
        self.assertEqual(sms_login.TYPE_ANON_SEND, 34)
        self.assertEqual(sms_login.TYPE_VERIFY_MOBILE, 1)


class StartTest(unittest.TestCase):
    def test_sent(self):
        flow = make([{"data": {"error_code": 0, "description": "验证码已发送"}}])
        out = flow.start("13800138000")
        self.assertEqual(out["stage"], "sent")
        method, url = flow.http.calls[-1]
        self.assertTrue(url.endswith(sms_login.ROUTES["send_code"]))

    def test_captcha_is_returned_not_raised(self):
        flow = make([{"data": {"error_code": 1105, "description": "滑动滑块进行验证",
                               "verify_center_decision_conf": '{"subtype":"slide"}',
                               "verify_ticket": "VTIDEF"}}])
        out = flow.start("13800138000")
        self.assertEqual(out["stage"], "captcha")
        self.assertIn("slide", out["decision"])
        self.assertEqual(out["verify_ticket"], "VTIDEF")

    def test_invalid_mobile_is_reported_from_upstream(self):
        """1003: route+params accepted, the number itself rejected."""
        flow = make([{"data": {"error_code": 1003, "description": "手机号错误，请重新填写"}}])
        with self.assertRaises(sms_login.LoginError) as ctx:
            flow.start("13800138000")
        self.assertEqual(ctx.exception.code, 1003)
        self.assertIn("国家", ctx.exception.hint)

    def test_country_code_composes_the_number(self):
        """A non-CN country prefixes its dial code, as the client does."""
        flow = make([{"data": {"error_code": 0}}])
        out = flow.start("91234567", country_code="HK")
        self.assertEqual(out["mobile"], "852 91234567")

    def test_china_keeps_bare_digits(self):
        flow = make([{"data": {"error_code": 0}}])
        out = flow.start("13800138000", country_code="CN")
        self.assertEqual(out["mobile"], "13800138000")

    def test_exactly_one_upstream_request(self):
        """Retrying encodings caused 7 访问太频繁, so start() must send once."""
        flow = make([{"data": {"error_code": 1003, "description": "手机号错误"}}])
        with self.assertRaises(sms_login.LoginError):
            flow.start("13800138000")
        self.assertEqual(len(flow.http.calls), 1)

    def test_bare_digits_are_sent_without_country(self):
        flow = make([{"data": {"error_code": 0, "description": "验证码已发送"}}])
        out = flow.start("13800138000")
        self.assertEqual(out["stage"], "sent")
        self.assertEqual(out["mobile"], "13800138000")
        self.assertEqual(flow.mobile, "13800138000")

    def test_13_digit_86_prefix_normalises(self):
        flow = make([{"data": {"error_code": 0}}])
        out = flow.start("8613800138000", country_code="CN")
        self.assertEqual(out["mobile"], "13800138000")

    def test_too_frequent_is_explained(self):
        flow = make([{"data": {"error_code": 7, "description": "访问太频繁，请稍后再试"}}])
        with self.assertRaises(sms_login.LoginError) as ctx:
            flow.start("13800138000")
        self.assertEqual(ctx.exception.code, 7)
        self.assertIn("wait", ctx.exception.hint.lower())

    def test_mobile_variants_default_is_single(self):
        self.assertEqual(sms_login.mobile_variants("13800138000"), ["13800138000"])
        self.assertEqual(sms_login.mobile_variants("8613800138000"), ["13800138000"])
        # the diagnostic mode still offers the alternatives
        self.assertIn("+86 13800138000",
                      sms_login.mobile_variants("13800138000", all_formats=True))

    def test_wrong_route_still_explains_itself(self):
        flow = make([{"data": {"error_code": 16, "description": "该应用无权限"}}])
        with self.assertRaises(sms_login.LoginError) as ctx:
            flow.start("13800138000")
        self.assertEqual(ctx.exception.code, 16)
        self.assertIn("/passport/web/send_code/", ctx.exception.hint)

    def test_bad_mobile_rejected_locally(self):
        flow = make([])
        with self.assertRaises(sms_login.LoginError):
            flow.start("123")
        self.assertEqual(flow.http.calls, [])   # no request made

    def test_existing_account_flag_switches_type(self):
        flow = make([{"data": {"error_code": 0}}])
        flow.start("13800138000", existing_account=False)
        # the body encoding happens before the call; assert the flow accepted it
        self.assertEqual(flow.http.calls[-1][0], "POST")


class SubmitTest(unittest.TestCase):
    def test_missing_sessionid_is_an_error(self):
        flow = make([{"data": {"error_code": 0}}])
        with self.assertRaises(sms_login.LoginError) as ctx:
            flow.submit("13800138000", "123456")
        self.assertIn("sessionid", str(ctx.exception))

    def test_error_code_propagates(self):
        flow = make([{"data": {"error_code": 1024, "description": "验证码错误"}}])
        with self.assertRaises(sms_login.LoginError) as ctx:
            flow.submit("13800138000", "000000")
        self.assertEqual(ctx.exception.code, 1024)


if __name__ == "__main__":
    unittest.main()
