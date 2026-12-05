"""Tests for the file-backed transcript store."""

import json
import shutil
import unittest
from pathlib import Path

from doubao_client.transcripts import TranscriptStore

TMP = Path(__file__).resolve().parent / "_tmp"


class StoreTest(unittest.TestCase):
    def setUp(self):
        TMP.mkdir(parents=True, exist_ok=True)
        self.path = TMP / "conv.json"
        if self.path.exists():
            self.path.unlink()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(TMP, ignore_errors=True)

    def test_append_and_history(self):
        s = TranscriptStore(self.path)
        s.append("c1", "user", "hi")
        s.append("c1", "assistant", "hello")
        self.assertEqual(s.history("c1"), [("user", "hi"), ("assistant", "hello")])

    def test_unknown_conversation_is_empty(self):
        s = TranscriptStore(self.path)
        self.assertEqual(s.history("nope"), [])

    def test_empty_inputs_ignored(self):
        s = TranscriptStore(self.path)
        s.append("", "user", "x")
        s.append("c1", "user", "")
        self.assertEqual(s.stats()["turns"], 0)

    def test_persists_across_instances(self):
        s1 = TranscriptStore(self.path)
        s1.append("c1", "user", "记住我")
        s2 = TranscriptStore(self.path)
        self.assertEqual(s2.history("c1"), [("user", "记住我")])
        # and it really is on disk
        raw = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(raw["c1"], [["user", "记住我"]])

    def test_turn_limit_keeps_the_tail(self):
        s = TranscriptStore(self.path, max_turns=2)
        for i in range(10):
            s.append("c1", "user", "q%d" % i)
            s.append("c1", "assistant", "a%d" % i)
        hist = s.history("c1")
        self.assertEqual(len(hist), 4)          # 2 turns * 2 entries
        self.assertEqual(hist[-1], ("assistant", "a9"))

    def test_conversation_limit_drops_the_oldest(self):
        s = TranscriptStore(self.path, max_conversations=2)
        for c in ("a", "b", "c"):
            s.append(c, "user", "x")
        self.assertEqual(s.stats()["conversations"], 2)
        self.assertEqual(s.history("a"), [])    # oldest evicted
        self.assertEqual(s.history("c"), [("user", "x")])

    def test_corrupt_file_does_not_raise(self):
        self.path.write_text("{not json", encoding="utf-8")
        s = TranscriptStore(self.path)
        self.assertEqual(s.history("c1"), [])
        s.append("c1", "user", "ok")
        self.assertEqual(s.history("c1"), [("user", "ok")])

    def test_forget(self):
        s = TranscriptStore(self.path)
        s.append("c1", "user", "x")
        self.assertTrue(s.forget("c1"))
        self.assertFalse(s.forget("c1"))
        self.assertEqual(s.history("c1"), [])

    def test_malformed_entries_are_dropped_on_load(self):
        self.path.write_text(json.dumps({
            "c1": [["user", "keep"], ["bad"], ["user", 1, 2], ["assistant", "ok"]],
            "c2": "not a list",
        }), encoding="utf-8")
        s = TranscriptStore(self.path)
        self.assertEqual(s.history("c1"), [("user", "keep"), ("assistant", "ok")])
        self.assertEqual(s.history("c2"), [])


if __name__ == "__main__":
    unittest.main()
