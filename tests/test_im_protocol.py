"""Offline tests for the /chat/completion protocol layer.

Frames below are copied from real responses (see docs/CLIENT_PROTOCOL.md), so a
regression in the decoder shows up without touching the network.
"""

import json
import unittest

from doubao_client import im_protocol as im


ACK = {"query_list": [{"question_id": "63830255119586306",
                       "local_message_id": "1796433852830_6d5d",
                       "message_index": 1}],
       "ack_client_meta": {"conversation_id": "38458451436107778",
                           "local_conversation_id": "1796433852830_851b",
                           "conversation_type": 3,
                           "section_id": "38458451436108034"}}

FIRST_BLOCK = {"content": {"content_block": [{
    "block_type": 10000, "block_id": "10776187388221954",
    "content": {"text_block": {"text": "收到"}}, "is_finish": False}]}}

DELTA = {"message_id": "63830255119591938", "patch_op": [{
    "patch_object": 1, "patch_type": 1,
    "patch_value": {"content_block": [{
        "block_type": 10000, "block_id": "10776187388221954",
        "content": {"text_block": {"text": "什么"}}, "is_finish": False}]}}]}

TTS_ONLY = {"message_id": "63830255119591938", "patch_op": [{
    "patch_object": 111, "patch_type": 1,
    "patch_value": {"tts_content": "什么"}}]}

FINISH = {"end_type": 1, "msg_finish_attr": {"msgid": "63830255119591938",
                                             "brief": "收到，有什么需要我帮忙的吗？"}}

ERROR = {"error_code": 710020202, "error_msg": "common invalid param",
         "extra": {"is_replay": "false"}}

SUGGEST = {"message_id": "63830255119591938", "patch_op": [{
    "patch_object": 50, "patch_type": 1,
    "patch_value": {"ext": {"has_suggest": "1", "sp_v2": json.dumps(
        [{"suggest_type": 1, "content": " 你都有些什么功能？"}], ensure_ascii=False)}}}]}


class BodyTest(unittest.TestCase):
    def test_text_block_shape(self):
        """The shape that actually delivers text (verified against upstream)."""
        blk = im.text_block("你好")
        self.assertEqual(blk["block_type"], im.BLOCK_TEXT)
        self.assertEqual(blk["content"]["text_block"]["text"], "你好")
        # the two shapes that silently failed must not come back
        self.assertNotIn("content_obj", blk)

    def test_body_new_conversation(self):
        body = im.chat_body("hi")
        self.assertTrue(body["option"]["need_create_conversation"])
        self.assertEqual(body["client_meta"]["conversation_id"], "")
        self.assertEqual(len(body["messages"]), 1)
        self.assertEqual(body["messages"][0]["message_status"], 1)
        self.assertIn("local_message_id", body["messages"][0])
        self.assertTrue(body["option"]["unique_key"])

    def test_body_continue_conversation(self):
        body = im.chat_body("again", conversation_id="38458451436107778")
        self.assertFalse(body["option"]["need_create_conversation"])
        self.assertEqual(body["client_meta"]["conversation_id"], "38458451436107778")

    def test_blocks_order_attachments_first(self):
        body = im.chat_body("q", extra_blocks=[{"block_type": 1, "content": {}}])
        kinds = [b["block_type"] for b in body["messages"][-1]["content_block"]]
        self.assertEqual(kinds, [1, im.BLOCK_TEXT])


class HistoryTest(unittest.TestCase):
    """Multi-turn works by replaying the turns, not by conversation_id alone."""

    def test_history_is_replayed_in_order(self):
        body = im.chat_body("第二个问题",
                            history=[("user", "第一个问题"), ("assistant", "第一个回答")])
        msgs = body["messages"]
        self.assertEqual(len(msgs), 3)          # 2 history + 1 new
        self.assertEqual(msgs[0]["content_block"][0]["content"]["text_block"]["text"],
                         "第一个问题")
        self.assertEqual(msgs[1]["content_block"][0]["content"]["text_block"]["text"],
                         "第一个回答")
        self.assertEqual(msgs[2]["content_block"][0]["content"]["text_block"]["text"],
                         "第二个问题")

    def test_user_and_assistant_statuses_differ(self):
        body = im.chat_body("q", history=[("user", "u"), ("assistant", "a")])
        msgs = body["messages"]
        self.assertEqual(msgs[0]["message_status"], im.STATUS_AVAILABLE)      # user
        self.assertEqual(msgs[1]["message_status"], im.STATUS_FROM_ASSISTANT) # assistant
        self.assertEqual(msgs[2]["message_status"], im.STATUS_AVAILABLE)      # new turn

    def test_empty_history_entries_are_skipped(self):
        body = im.chat_body("q", history=[("user", ""), ("assistant", "a")])
        self.assertEqual(len(body["messages"]), 2)


class DecodeTest(unittest.TestCase):
    def test_heartbeat_is_ignored(self):
        d = im.decode({})
        self.assertEqual(d.kind, "other")
        self.assertEqual(d.text, "")

    def test_ack_gives_conversation_id(self):
        d = im.decode(ACK)
        self.assertEqual(d.kind, "ack")
        self.assertEqual(d.conversation_id, "38458451436107778")

    def test_first_block_uses_content_key(self):
        d = im.decode(FIRST_BLOCK)
        self.assertEqual(d.text, "收到")
        self.assertIn(10000, d.block_types)

    def test_delta_patch(self):
        d = im.decode(DELTA)
        self.assertEqual(d.text, "什么")
        self.assertEqual(d.kind, "text")

    def test_tts_mirror_is_dropped(self):
        d = im.decode(TTS_ONLY)
        self.assertEqual(d.text, "")
        self.assertNotEqual(d.kind, "text")

    def test_finish(self):
        d = im.decode(FINISH)
        self.assertEqual(d.kind, "finish")

    def test_error(self):
        d = im.decode(ERROR)
        self.assertEqual(d.kind, "error")
        self.assertEqual(d.error_code, 710020202)

    def test_suggestions(self):
        d = im.decode(SUGGEST)
        self.assertEqual(d.suggestions, ["你都有些什么功能？"])

    def test_text_accumulates_across_both_paths(self):
        frames = [FIRST_BLOCK, DELTA, TTS_ONLY, FINISH]
        text = "".join(im.decode(f).text for f in frames)
        self.assertEqual(text, "收到什么")


class StreamParseTest(unittest.TestCase):
    def test_iter_frames_handles_partials(self):
        payload = b'data: {}\n\ndata: {"a": 1}\n\ndata: {"b"'
        chunks = [payload[:6], payload[6:20], payload[20:]]

        class R:
            def iter_content(self, chunk_size=None):
                for c in chunks:
                    yield c

        frames = list(im.iter_frames(R()))
        self.assertEqual(frames[0], {})
        self.assertEqual(frames[1], {"a": 1})

    def test_iter_frames_skips_done(self):
        class R:
            def iter_content(self, chunk_size=None):
                yield b'data: {"a": 1}\n'
                yield b'data: [DONE]\n'

        self.assertEqual(list(im.iter_frames(R())), [{"a": 1}])


if __name__ == "__main__":
    unittest.main()
