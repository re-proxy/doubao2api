"""Offline tests for image/video generation (protocol + OpenAI endpoints)."""

import json
import threading
import time
import unittest
import urllib.error
import urllib.request

from doubao_client import media, server
from doubao_client.session import Session


def sse(event_type, event_data, event_id=0):
    return "data: " + json.dumps({"event_type": event_type, "event_data": event_data,
                                  "event_id": str(event_id)}, ensure_ascii=False) + "\n\n"


def image_2010_frame():
    content = json.dumps({"data": [{
        "key": "img-key-1",
        "image_ori": {"url": "https://p3.doubao.com/ori.png~tplv-x"},
        "image_preview": {"url": "https://p3.doubao.com/preview.png~tplv-x"},
    }]})
    message = json.dumps({"content_type": 2010, "content": content})
    payload = json.dumps({"message": message, "conversation_id": "123456789012345678"})
    return sse(2001, payload)


def image_2074_frame():
    content = json.dumps({"creations": [{"image": {
        "image_thumb": {"url": "https://a.example/3.png"}, "key": "k3"}}]})
    message = json.dumps({"content_type": 2074, "content": content})
    payload = json.dumps({"message": message})
    return sse(2001, payload)


def video_2021_frame():
    content = json.dumps({"data": [{"video_url": "https://a.example/v.mp4",
                                    "cover_url": "https://a.example/c.jpg"}]})
    message = json.dumps({"content_type": 2021, "content": content})
    payload = json.dumps({"message": message})
    return sse(2001, payload)


class BodyTest(unittest.TestCase):
    def test_image_body_shape(self):
        b = media.build_image_body("一只猫", ratio="16:9")
        self.assertEqual(b["messages"][0]["content_type"], 2009)
        content = json.loads(b["messages"][0]["content"])
        self.assertEqual(content["model"], media.DEFAULT_IMAGE_MODEL)
        self.assertEqual(content["ratio"], "16:9")
        self.assertEqual(content["text"], "一只猫")
        self.assertEqual(b["messages"][0]["skill"]["skill_type"], 3)

    def test_image_style_is_appended(self):
        b = media.build_image_body("一只猫", style="水彩")
        content = json.loads(b["messages"][0]["content"])
        self.assertIn("水彩", content["text"])

    def test_video_body_has_chat_ability(self):
        b = media.build_video_body("一只猫奔跑", duration=5, ratio="16:9")
        self.assertEqual(b["chat_ability"]["ability_type"], 17)
        param = json.loads(b["chat_ability"]["ability_param"])
        self.assertEqual(param["duration"], 5)
        self.assertEqual(param["ratio"], "16:9")
        self.assertEqual(param["model"], "seedance_v2.0_fast")
        self.assertIn("不要询问确认", b["messages"][0]["content_block"][0]["content"]["text_block"]["text"])

    def test_ability_model_mapping(self):
        self.assertEqual(media.ability_model("Seedance 2.5"), "seedance_v2.5")
        self.assertEqual(media.ability_model("Seedance 2.0 Mini"), "seedance_v2.0_fast")
        self.assertEqual(media.ability_model("Seedance 2.0"), "seedance_v2.0")
        self.assertEqual(media.ability_model("seedance_v2.0"), "seedance_v2.0")


class ParseTest(unittest.TestCase):
    def test_extract_image_2010(self):
        frames = media.events_from_text(image_2010_frame())
        urls = media.extract_image_urls(frames)
        self.assertEqual(urls, ["https://p3.doubao.com/ori.png~tplv-x"])

    def test_extract_image_2074(self):
        frames = media.events_from_text(image_2074_frame())
        self.assertEqual(media.extract_image_urls(frames), ["https://a.example/3.png"])

    def test_dedupe_by_key(self):
        s = image_2010_frame() + image_2010_frame().replace("ori.png", "ori2.png")
        frames = media.events_from_text(s)
        urls = media.extract_image_urls(frames)
        self.assertEqual(len(urls), 1)

    def test_extract_video_2021(self):
        frames = media.events_from_text(video_2021_frame())
        v = media.extract_video_urls(frames)
        self.assertEqual(v[0]["url"], "https://a.example/v.mp4")
        self.assertEqual(v[0]["cover"], "https://a.example/c.jpg")

    def test_conversation_id_from_ack(self):
        raw = ('data: {"query_list":[],"ack_client_meta":{"conversation_id":"38460943459667970"}}\n\n')
        frames = media.events_from_text(raw)
        self.assertEqual(media.extract_conversation_id(raw, frames), "38460943459667970")

    def test_blocker_detects_session_expiry(self):
        b = media.find_blocker('{"code":710012001,"msg":"登录已过期，请重新登录"}', [])
        self.assertEqual(b[0], "not_logged_in")

    def test_blocker_detects_rate(self):
        b = media.find_blocker("当前服务访问频繁，请稍后重试", [])
        self.assertEqual(b[0], "risk_control")
        self.assertEqual(b[1], 710022002)

    def test_blocker_event_2005(self):
        f = media.events_from_text(sse(2005, json.dumps({"code": 710022004, "message": "x"})))
        b = media.find_blocker("", f)
        self.assertEqual(b[0], "risk_control")


class VideoMessageTest(unittest.TestCase):
    def _msg(self):
        blocks = [
            {"block_id": "b1", "block_type": 10000,
             "content": json.dumps({"text": "你的视频生成好了。"}),
             "content_v2": json.dumps({"text_block": {"text": "你的视频生成好了。"}})},
            {"block_id": "b2", "block_type": 2074,
             "content": json.dumps({"creations": [{"type": 2, "video": {
                 "download_url": "https://v.example/v.mp4?a=1\\u0026b=2",
                 "cover": {"image_preview": {"url": "https://c.example/c.jpg"}},
                 "vid": "v123", "duration": 5.057}}]})},
        ]
        return {"content": json.dumps(blocks), "content_type": 9999}

    def test_video_from_messages(self):
        v = media.video_from_messages([self._msg()])
        self.assertIsNotNone(v)
        self.assertEqual(v["url"], "https://v.example/v.mp4?a=1&b=2")
        self.assertEqual(v["cover_url"], "https://c.example/c.jpg")
        self.assertEqual(v["vid"], "v123")

    def test_no_video_returns_none(self):
        self.assertIsNone(media.video_from_messages([{"content": "[]"}]))


class MediaStub:
    def __init__(self):
        self.session = Session()
        self.sign_mode = "stub"
        self.image_requests = []
        self.video_requests = []

    def generate_image(self, prompt, *, model="", ratio="1:1", style="", timeout=180.0):
        self.image_requests.append((prompt, model, ratio, style))
        return ["https://img.example/1.png"]

    def generate_video(self, prompt, *, model="", duration=10, ratio="16:9", timeout=600.0,
                       poll_interval=6.0):
        self.video_requests.append((prompt, model, duration, ratio))
        return {"url": "https://vid.example/v.mp4", "cover_url": "https://vid.example/c.jpg",
                "conversation_id": "conv-9", "message": "ok"}

    def health(self):
        return {"logged_in": True}


class MediaEndpointTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.stub = MediaStub()
        server.STATE["client"] = cls.stub
        cls.httpd = server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        cls.httpd.daemon_threads = True
        cls.port = cls.httpd.server_address[1]
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()
        time.sleep(0.2)

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        server.STATE["client"] = None

    def url(self, path):
        return "http://127.0.0.1:%d%s" % (self.port, path)

    def post(self, path, payload):
        req = urllib.request.Request(self.url(path), data=json.dumps(payload).encode(),
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def test_models_list_includes_media(self):
        with urllib.request.urlopen(self.url("/v1/models"), timeout=5) as r:
            data = json.loads(r.read())
        ids = {m["id"] for m in data["data"]}
        self.assertIn("Seedream 4.5", ids)
        self.assertIn("Seedance 2.0 Mini", ids)

    def test_images_generations(self):
        code, body = self.post("/v1/images/generations",
                               {"prompt": "一只猫", "model": "Seedream 4.5"})
        self.assertEqual(code, 200)
        self.assertEqual(body["data"][0]["url"], "https://img.example/1.png")
        self.assertIn("created", body)
        self.assertEqual(self.stub.image_requests[-1][1], "Seedream 4.5")

    def test_images_requires_prompt(self):
        code, body = self.post("/v1/images/generations", {})
        self.assertEqual(code, 400)
        self.assertIn("prompt", body["error"]["message"])

    def test_video_generations(self):
        code, body = self.post("/v1/videos/generations",
                               {"prompt": "一只猫奔跑", "duration": 5})
        self.assertEqual(code, 200)
        self.assertEqual(body["status"], "completed")
        self.assertEqual(body["data"][0]["url"], "https://vid.example/v.mp4")
        self.assertEqual(self.stub.video_requests[-1][2], 5)


class ArchiveTest(unittest.TestCase):
    def test_extract_ack_meta(self):
        frames = media.events_from_text(
            'data: {"query_list":[],"ack_client_meta":{"conversation_id":"12345",'
            '"local_conversation_id":"local_9"}}\n\n')
        meta = media.extract_ack_meta("", frames)
        self.assertEqual(meta.get("conversation_id"), "12345")
        self.assertEqual(meta.get("local_conversation_id"), "local_9")

    def test_archive_posts_expected_body(self):
        from doubao_client.client import DoubaoClient

        calls = {}

        class FakeResp:
            def json(self):
                return {"code": 0, "msg": ""}

        class FakeHTTP:
            def post(self, url, **kw):
                calls["url"] = url
                calls["kw"] = kw
                return FakeResp()

        c = DoubaoClient(Session(), sign_mode="none")
        c.http = FakeHTTP()
        ok = c._archive_conversation("cid1", "local_1", bot_id="bot")
        self.assertTrue(ok)
        self.assertTrue(calls["url"].endswith("/alice/conversation/archive"))
        body = calls["kw"]["json"]
        self.assertEqual(body["conversation_id"], "cid1")
        self.assertEqual(body["local_conversation_id"], "local_1")
        self.assertEqual(body["bot_id"], "bot")

    def test_archive_false_on_error_code(self):
        from doubao_client.client import DoubaoClient

        class FakeResp:
            def json(self):
                return {"code": 710010202, "msg": "x"}

        class FakeHTTP:
            def post(self, url, **kw):
                return FakeResp()

        c = DoubaoClient(Session(), sign_mode="none")
        c.http = FakeHTTP()
        self.assertFalse(c._archive_conversation("cid1"))

    def test_archive_false_without_conversation(self):
        from doubao_client.client import DoubaoClient

        c = DoubaoClient(Session(), sign_mode="none")
        self.assertFalse(c._archive_conversation(""))


class ConfirmationTest(unittest.TestCase):
    def test_message_text_and_needs_confirmation(self):
        msg = {"index": 2, "content": json.dumps([{
            "block_type": 10000,
            "content": json.dumps({"text": "视频生成消耗较高……是否按以上参数开始生成视频？"})}])}
        self.assertIn("是否按以上参数", media.message_text(msg))
        self.assertTrue(media.needs_confirmation(media.message_text(msg)))

    def test_acceptance_is_not_confirmation(self):
        self.assertFalse(media.needs_confirmation(
            "本次使用 Seedance 2.0 Mini 生成，大约需要 1-3 分钟。视频生成好后，我会主动发送给你。"))
        self.assertFalse(media.needs_confirmation(""))
        self.assertFalse(media.needs_confirmation("你的视频生成好了。"))

    def test_latest_message_text_picks_highest_index(self):
        msgs = [
            {"index": 1, "content": json.dumps([{"block_type": 10000,
             "content": json.dumps({"text": "user prompt"})}])},
            {"index": 2, "content": json.dumps([{"block_type": 10000,
             "content": json.dumps({"text": "确认后我再开始生成视频"})}])},
        ]
        self.assertIn("确认后", media.latest_message_text(msgs))
        self.assertTrue(media.needs_confirmation(media.latest_message_text(msgs)))


if __name__ == "__main__":
    unittest.main()
