"""Tests for the block-level protocol (proto_version 2)."""

import unittest

from doubao_client import block_protocol as bp


FIRST = {"blocks": [{
    "id": "b1", "content_type": 10000, "content": '{"text_block":{"text":"收"}}',
    "pid": "", "meta_infos": [], "reset": True, "is_finish": False, "deleted": False}]}

DELTA = {"blocks": [{
    "id": "b1", "content_type": 10000, "content": '{"text_block":{"text":"到"}}',
    "pid": "", "reset": False, "is_finish": False, "deleted": False}]}

THINK = {"blocks": [{
    "id": "t1", "content_type": 10040, "content": '{"text_block":{"text":"先想"}}',
    "pid": "", "reset": True, "is_finish": False, "deleted": False}]}

FINISH = {"blocks": [{
    "id": "b1", "content_type": 10000, "content": "{}",
    "reset": False, "is_finish": True, "deleted": False}]}

DELETED = {"blocks": [{"id": "b1", "content_type": 10000, "content": "{}",
                      "reset": False, "is_finish": False, "deleted": True}]}

VERSION2 = {"proto_version": 2}
ACK = {"ack_client_meta": {"conversation_id": "38458452011311362"}}


class ParseTest(unittest.TestCase):
    def test_parse_normalises_content_obj(self):
        blocks = bp.parse_blocks(FIRST)
        self.assertEqual(len(blocks), 1)
        b = blocks[0]
        self.assertEqual(b.id, "b1")
        self.assertEqual(b.content_type, 10000)
        self.assertEqual(b.content_obj, {"text_block": {"text": "收"}})
        self.assertTrue(b.reset)
        self.assertTrue(b.is_text)

    def test_think_block_detected(self):
        b = bp.parse_blocks(THINK)[0]
        self.assertTrue(b.is_think)
        self.assertFalse(b.is_text)
        self.assertEqual(b.text(), "先想")

    def test_nested_and_string_payloads(self):
        nested = {"data": {"blocks": FIRST["blocks"]}}
        self.assertEqual(len(bp.parse_blocks(nested)), 1)
        as_string = {"data": '{"blocks": [{"id": "x", "content_type": 10000, '
                             '"content": {"text_block": {"text": "hi"}}}]}'}
        self.assertEqual(bp.parse_blocks(as_string)[0].text(), "hi")


class AssemblerTest(unittest.TestCase):
    def test_first_block_then_delta_appends(self):
        a = bp.MessageAssembler()
        d1 = a.apply(bp.parse_blocks(FIRST))
        d2 = a.apply(bp.parse_blocks(DELTA))
        self.assertEqual(d1["text"], "收")
        self.assertEqual(d2["text"], "")     # delta was merged, not re-emitted
        self.assertEqual(a.text("text"), "收到")

    def test_reset_replaces(self):
        a = bp.MessageAssembler()
        a.apply(bp.parse_blocks(FIRST))
        reset = {"blocks": [{"id": "b1", "content_type": 10000,
                             "content": '{"text_block":{"text":"新"}}',
                             "reset": True}]}
        d = a.apply(bp.parse_blocks(reset))
        self.assertEqual(d["text"], "新")
        self.assertEqual(a.text("text"), "新")

    def test_deleted_removes(self):
        a = bp.MessageAssembler()
        a.apply(bp.parse_blocks(FIRST))
        a.apply(bp.parse_blocks(DELETED))
        self.assertEqual(a.text("text"), "")

    def test_think_and_text_are_separate_channels(self):
        a = bp.MessageAssembler()
        a.apply(bp.parse_blocks(THINK))
        a.apply(bp.parse_blocks(FIRST))
        self.assertEqual(a.text("think"), "先想")
        self.assertEqual(a.text("text"), "收")
        self.assertEqual(a.types(), {10040: 1, 10000: 1})

    def test_finish_marks_block(self):
        a = bp.MessageAssembler()
        a.apply(bp.parse_blocks(FIRST))
        a.apply(bp.parse_blocks(FINISH))
        self.assertTrue(a.blocks["b1"].finish)


class DecodeTest(unittest.TestCase):
    def test_version_event(self):
        d = bp.decode_block_frame(VERSION2)
        self.assertEqual(d.kind, "version")
        self.assertEqual(d.proto_version, 2)

    def test_block_delta_channels(self):
        d = bp.decode_block_frame(THINK)
        self.assertEqual(d.kind, "think")
        self.assertEqual(d.think, "先想")
        self.assertIn(10040, d.block_types)

    def test_ack_conversation_id(self):
        d = bp.decode_block_frame(ACK)
        self.assertEqual(d.conversation_id, "38458452011311362")

    def test_error(self):
        d = bp.decode_block_frame({"error_code": 710022004, "error_msg": "rate limited"})
        self.assertEqual(d.kind, "error")
        self.assertEqual(d.error_code, 710022004)

    def test_finish(self):
        self.assertEqual(bp.decode_block_frame({"end_type": 1}).kind, "finish")

    def test_heartbeat(self):
        self.assertEqual(bp.decode_block_frame({}).kind, "other")


if __name__ == "__main__":
    unittest.main()
