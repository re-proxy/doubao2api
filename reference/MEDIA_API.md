# 生图 / 视频：实测协议

两件事都是 2026-12-17 用实盘会话（36 cookie，`user_token`+`sessionid`）跑通的。

## 生图

```
POST /samantha/chat/completion      （签名 + 桌面 query，和对话同一套 _signed）
```

请求体要点（`media.build_image_body`）：

- `messages[0].content_type = 2009`
- `messages[0].content` = JSON 字符串：`{text, model, template_type:"placeholder",
  use_creation:false, ratio}`
- `messages[0].skill = {skill_type:3, skill_type_no_default:3, skill_id:"3", skill_id_no_default:"3"}`
- `completion_option`: `launch_stage:1, message_from:0, memory_type:2, ...`
- `local_conversation_id` / `local_message_id`

响应是 `event_type` 帧的 SSE（`{event_type, event_data}`）：

- `event_type=2001`，`event_data` 再包一层 `message`（JSON 字符串），里面
  `content_type=2010` 且 `content` 是 JSON 字符串 `{"data":[{...}]}`
- 图片 URL 在 `data[].image_ori / image_raw / image_preview / image_thumb .url`，
  或 `2074` 帧的 `creations[].image`
- 同一 `key` 只取一张（优先 `image_ori`）

实测返回 1 张：

```
https://p26-flow-imagex-sign.byteimg.com/.../rc_gen_image/....jpeg~tplv-…png?...
```

## 视频

提交：

```
POST /chat/completion    （chat_ability）
```

请求体要点（`media.build_video_body`）：

- 文本块沿用 im 协议（`content_block[].content.text_block.text`）
- `chat_ability = {ability_type: 17, ability_param: '{"model":"seedance_v2.0_fast","duration":5,"ratio":"16:9"}'}`
  - 模型映射：`Seedance 2.5 → seedance_v2.5`，`Seedance 2.0 Mini → seedance_v2.0_fast`，
    `Seedance 2.0 → seedance_v2.0`
- prompt 前加 `生成视频：……。请直接按比例 X、时长 N 秒生成，不要询问确认，立即开始。`

响应是新的 im 流（`content_block` 补丁）。**没有 task_id**，只有一句
"本次使用 Seedance 2.0 Mini 生成，大约需要 1-3 分钟"，conversation id 在
`ack_client_meta.conversation_id`。

成片结果作为**新消息**出现在会话里。轮询：

```
POST /alice/conversation/latest_messagelist
body: {"request_list":[{"conversation_id":"...","batch_size":30}]}
```

- 这个接口用 **web query 参数、不签名** 才能通（`media.messagelist_query`）
- 旧 `/samantha/chat/thread/history` 已 404
- `/alice/message/list`、`/alice/message/list/v2` 返回 710010202

成片消息：

- `block_type 2074`，`content` = JSON 字符串 `{"creations":[{"type":2,"video":{...}}]}`
  （`content_v2.creation_block.creations` 同样内容）
- `video.download_url`（视频）和 `video.cover.image_preview.url`（封面）
- `video.vid` / `duration`

实测时序：提交 → 约 2-5 分钟 → 会话里出现 "你的视频生成好了。" 消息。

## 注意事项

- **web 会话约 1.5 小时就过期**（`710012001 登录已过期`， `/passport/account/info/v2/`
  也会返回 `error_code 13`）。过期后 `latest_messagelist` 也会返回 710012001，
  代码里必须把它当 `NotLoggedIn` 抛出来，**不能吞**（吞了会一直轮询到超时 → 504）。
- 一个视频任务失败时（额度用尽 / 违规），会话里会有一条提示消息，目前没有专门解析。
- **视频能力有时会先反问**：「视频方案…是否按以上参数开始生成视频？」（或「确认后我再开始
  生成视频」）——此时任务并没提交。`generate_video` 轮询时检测到这些确认问句，会自动在
  同一会话里回一句「确认，按以上参数开始生成」继续，然后接着等视频。
- 额度：视频/生图扣每日免费额度。

## 会话污染与清理（archive）

视频走 `/chat/completion` 的 `chat_ability`，上游把它当成会话里的 AI 创作来跑：
`client_meta.conversation_id` 传空 → **每提交一次就新建一个会话**，标题由 prompt
自动生成，侧栏里就是一条「生成…视频」。生图（`/samantha/chat/completion`，2009）不会建会话。

拿 `generate_video` 拿到 URL 之后默认调
`POST /alice/conversation/archive`（web query、不签名）把会话归档，侧栏消失。
body：`{conversation_id, bot_id, local_conversation_id}`，其中 local id 来自
`ack_client_meta.local_conversation_id`。返回值里多一个 `archived: true/false`；
归档失败不影响主流程（best effort）。`generate_video(..., archive=False)` 可关闭。
主 bundle 里没找到 delete 接口（只有 archive），所以用的是 archive。

注意：**上下文由我们本地发的 `messages` 决定**，不是 `conversation_id` 自动带出来的
（上游不会凭 conversation_id 记前文，chat 多轮是 `server.history_for` 在本地重放
transcript）。视频请求的 `messages` 只有当次 prompt —— 所以复用同一会话也不会把
旧产物塞进上下文；归档只是为了让侧栏干净。12-17 留下的 10 个测试视频会话已归档。

## 代码位置

- 协议 & 解析：`doubao_client/media.py`
- 客户端方法：`DoubaoClient.generate_image` / `generate_video` / `_latest_messages` / `_archive_conversation`
- HTTP 端点：`server.py` → `_images` / `_videos`
- 测试：`tests/test_media.py`
