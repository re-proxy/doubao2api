"""Offline tests for the OpenAI-compatible layer (no network, stub upstream)."""

import json
import threading
import time
import unittest
import urllib.request

from doubao_client import protocol, server
from doubao_client.session import Session


class StubClient:
    """Mimics DoubaoClient for the HTTP layer."""

    def __init__(self, text="你好世界", thinking="先想一下"):
        self.session = Session()
        self.sign_mode = "stub"
        self._text = text
        self._thinking = thinking
        self.calls = []
        self.last_conversation_id = "conv-42"

    def chat(self, prompt, *, need_deep_think=0, conversation_id="", bot_id="",
             history=(), **kw):
        self.calls.append((prompt, need_deep_think, conversation_id, list(history)))
        from doubao_client.client import ChatResult
        return ChatResult(text=self._text, thinking=self._thinking,
                          conversation_id="conv-42")

    def chat_stream(self, prompt, *, need_deep_think=0, conversation_id="", bot_id="",
                    history=(), **kw):
        self.calls.append((prompt, need_deep_think, conversation_id, list(history)))
        from doubao_client import im_protocol as im
        yield im.Delta(kind="ack", conversation_id="conv-42")
        # a reasoning block would arrive as a non-text block type; the server
        # maps those to reasoning_content, visible text to content
        if self._thinking:
            yield im.Delta(kind="text", text=self._thinking,
                           block_types=[im.BLOCK_THINK])
        yield im.Delta(kind="text", text=self._text[:2], block_types=[im.BLOCK_TEXT])
        yield im.Delta(kind="text", text=self._text[2:], block_types=[im.BLOCK_TEXT])
        yield im.Delta(kind="finish", conversation_id="conv-42")

    def health(self):
        return {"logged_in": True, "alive": True}


class ServerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.stub = StubClient()
        server.STATE["client"] = cls.stub
        cls.httpd = server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        cls.httpd.daemon_threads = True
        cls.port = cls.httpd.server_address[1]
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()
        time.sleep(0.2)

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        server.STATE["client"] = None

    def url(self, path):
        return "http://127.0.0.1:%d%s" % (self.port, path)

    def test_health(self):
        with urllib.request.urlopen(self.url("/health"), timeout=5) as r:
            data = json.loads(r.read())
        self.assertEqual(data["status"], "ok")

    def test_models(self):
        with urllib.request.urlopen(self.url("/v1/models"), timeout=5) as r:
            data = json.loads(r.read())
        ids = {m["id"] for m in data["data"]}
        self.assertIn("doubao-think", ids)

    def test_non_stream(self):
        body = json.dumps({"model": "doubao-think",
                           "messages": [{"role": "user", "content": "hi"}]}).encode()
        req = urllib.request.Request(self.url("/v1/chat/completions"), data=body,
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=10) as r:
            data = json.loads(r.read())
        self.assertEqual(data["object"], "chat.completion")
        msg = data["choices"][0]["message"]
        self.assertEqual(msg["content"], "你好世界")
        self.assertEqual(msg["reasoning_content"], "先想一下")
        self.assertEqual(data["conversation_id"], "conv-42")
        self.assertEqual(self.stub.calls[-1][1], 1)  # think mode

    def test_stream(self):
        body = json.dumps({"model": "doubao", "stream": True,
                           "messages": [{"role": "user", "content": "hi"}]}).encode()
        req = urllib.request.Request(self.url("/v1/chat/completions"), data=body,
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=10) as r:
            raw = r.read().decode()
        chunks = [json.loads(line[5:]) for line in raw.splitlines()
                  if line.startswith("data: ") and line[5:].strip() != "[DONE]"]
        self.assertTrue(any(c["choices"][0]["delta"].get("reasoning_content") for c in chunks))
        text = "".join(c["choices"][0]["delta"].get("content", "") for c in chunks)
        self.assertEqual(text, "你好世界")
        self.assertEqual(chunks[-1]["choices"][0]["finish_reason"], "stop")

    def test_empty_messages(self):
        body = json.dumps({"model": "doubao", "messages": []}).encode()
        req = urllib.request.Request(self.url("/v1/chat/completions"), data=body,
                                     headers={"Content-Type": "application/json"})
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(req, timeout=10)
        self.assertEqual(ctx.exception.code, 400)

    def test_unknown_model(self):
        body = json.dumps({"model": "nope", "messages": [{"role": "user", "content": "hi"}]}).encode()
        req = urllib.request.Request(self.url("/v1/chat/completions"), data=body,
                                     headers={"Content-Type": "application/json"})
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(req, timeout=10)
        self.assertEqual(ctx.exception.code, 400)


class FlattenTest(unittest.TestCase):
    def test_system_and_history(self):
        prompt, images = server.flatten_messages([
            {"role": "system", "content": "你是助手"},
            {"role": "user", "content": "我叫小明"},
            {"role": "assistant", "content": "你好小明"},
            {"role": "user", "content": [{"type": "text", "text": "我叫什么？"},
                                         {"type": "image_url", "image_url": {"url": "https://a/b.png"}}]},
        ])
        self.assertIn("你是助手", prompt)
        self.assertIn("assistant: 你好小明", prompt)
        self.assertIn("我叫什么？", prompt)
        self.assertEqual(images, ["https://a/b.png"])


if __name__ == "__main__":
    unittest.main()
