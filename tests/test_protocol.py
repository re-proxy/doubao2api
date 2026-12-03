"""Offline tests: protocol decoding, payload shapes, message flattening."""

import json
import unittest

from doubao_client import protocol
from doubao_client.protocol import EventType, ContentType


class TestSSE(unittest.TestCase):
    def test_iter_frames(self):
        lines = [
            "",
            "data: {\"event_data\":\"{}\",\"event_id\":\"0\",\"event_type\":2003}",
            "data: [DONE]",
            "event: ping",
        ]
        frames = list(protocol.iter_sse_frames(lines))
        self.assertEqual(len(frames), 1)
        self.assertEqual(frames[0]["event_type"], 2003)

    def test_risk_control_frame(self):  # captured live from the real endpoint
        frame = {
            "event_data": json.dumps({"code": 710022002, "message": "block"}),
            "event_id": "0",
            "event_type": 2005,
        }
        ev = protocol.decode_event(frame)
        self.assertEqual(ev.event_type, int(EventType.ERR))
        self.assertEqual(ev.error_code, 710022002)

    def test_text_delta(self):
        frame = {
            "event_data": json.dumps({
                "message": {"content_type": 2001, "content": json.dumps({"text": "你好"}),
                            "conversation_id": "123"},
            }, ensure_ascii=False),
            "event_id": "3",
            "event_type": 2001,
        }
        ev = protocol.decode_event(frame)
        self.assertEqual(ev.text, "你好")
        self.assertEqual(ev.think, "")
        self.assertEqual(ev.conversation_id, "123")

    def test_think_delta(self):
        frame = {
            "event_data": json.dumps({
                "message": {"content_type": 10040, "content": json.dumps({"text": "先想想"})},
            }, ensure_ascii=False),
            "event_type": 2001,
        }
        ev = protocol.decode_event(frame)
        self.assertEqual(ev.think, "先想想")
        self.assertEqual(ev.text, "")

    def test_think_key_channel(self):
        frame = {
            "event_data": json.dumps({
                "message": {"content_type": 2008, "content": json.dumps({"think": "推理"})},
            }, ensure_ascii=False),
            "event_type": 2001,
        }
        ev = protocol.decode_event(frame)
        self.assertEqual(ev.think, "推理")

    def test_fin(self):
        ev = protocol.decode_event({"event_data": "{}", "event_type": 2003})
        self.assertTrue(ev.is_final)


class TestPayload(unittest.TestCase):
    def test_modes(self):
        self.assertEqual(protocol.deep_think_flags(0), (False, False))
        self.assertEqual(protocol.deep_think_flags(1), (True, False))
        self.assertEqual(protocol.deep_think_flags(3), (True, True))

    def test_chat_body_text(self):
        body = protocol.chat_body("hello", need_deep_think=0)
        self.assertEqual(len(body["messages"]), 1)
        msg = body["messages"][0]
        self.assertEqual(msg["content_type"], int(ContentType.TEXT))
        self.assertEqual(json.loads(msg["content"]), {"text": "hello"})
        self.assertTrue(body["completion_option"]["need_create_conversation"])
        self.assertFalse(body["completion_option"]["use_deep_think"])
        self.assertIn("local_conversation_id", body)
        self.assertIn("local_message_id", body)

    def test_chat_body_with_conversation(self):
        body = protocol.chat_body("hi", conversation_id="conv-1")
        self.assertEqual(body["conversation_id"], "conv-1")
        self.assertFalse(body["completion_option"]["need_create_conversation"])

    def test_chat_body_attachments_before_text(self):
        body = protocol.chat_body("describe", images=[protocol.image_block("https://x/y.png")])
        kinds = [m["content_type"] for m in body["messages"]]
        self.assertEqual(kinds, [int(ContentType.ATTACHMENT), int(ContentType.TEXT)])
        payload = json.loads(body["messages"][0]["content"])
        self.assertEqual(payload["attachment_block"]["attachments"][0]["type"], 1)

    def test_file_block(self):
        fb = protocol.file_block("tos-cn-i-x/y.pdf", "y.pdf", 1234, "pdf")
        self.assertEqual(fb["type"], 3)
        self.assertEqual(fb["file"]["uri"], "tos-cn-i-x/y.pdf")


if __name__ == "__main__":
    unittest.main()
