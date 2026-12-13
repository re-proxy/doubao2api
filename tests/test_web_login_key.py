"""Pin what the request audit proved about cookies."""

import unittest

from doubao_client.session import Session


class WebLoginKeyTest(unittest.TestCase):
    """A sessionid alone is not a web login.

    Captured from a logged-in Chrome: the business requests carry user_token and
    flow_cur_user_sec_id, never sessionid. A jar with only sessionid answers
    710012001 登录已过期 from /chat/completion.
    """

    def test_user_token_counts(self):
        s = Session()
        s.cookies["user_token"] = "x"
        self.assertTrue(s.has_login())
        self.assertTrue(s.has_web_login())

    def test_flow_cur_user_sec_id_counts(self):
        s = Session()
        s.cookies["flow_cur_user_sec_id"] = "x"
        self.assertTrue(s.has_web_login())

    def test_sessionid_alone_is_importable_but_not_a_web_login(self):
        s = Session()
        s.cookies["sessionid"] = "x"
        self.assertTrue(s.has_login(), "should still be importable")
        self.assertFalse(s.has_web_login(),
                         "but the web API does not accept it")

    def test_empty_is_neither(self):
        s = Session()
        self.assertFalse(s.has_login())
        self.assertFalse(s.has_web_login())


if __name__ == "__main__":
    unittest.main()
