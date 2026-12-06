# 客户端协议笔记（2.37.18）

## 0. 更正：主对话端点是 `/chat/completion`

早期版本的本文件把 `/samantha/chat/completion` 当成主接口——**错了**。
它是个侧接口：能回答，但**永远回 `conversation_id=0`，也从不输出思维链**。
桌面客户端真正的主引擎在 `biz.pak` 条目 `e02730_2735.js`（保留着
`../../im-sdk/protocol/src/transform/uplink.ts` 这样的原始模块路径），走的是：

```
POST /chat/completion?<common params>&tz_name=Asia/Shanghai
Content-Type: application/json; encoding=utf-8
Agw-Js-Conv: str
```

请求体（`createChatQueryUplinkBody()` 的产物）：

```jsonc
{
  "client_meta": {
    "local_conversation_id": "<ms>_<uuid>",
    "conversation_id": "",            // 续接时填上一轮的
    "bot_id": "7338286299411103781",
    "last_section_id": "", "last_message_index": 0, "local_permissions": []
  },
  "messages": [{
    "local_message_id": "<ms>_<uuid>",
    "content_block": [{
      "block_type": 10000,
      "content": { "text_block": { "text": "你的问题" } }   // ← 关键
    }],
    "message_status": 1
  }],
  "option": {
    "need_deep_think": 1, "need_create_conversation": true,
    "create_time_ms": 1796..., "unique_key": "<uuid>", "start_seq": 0,
    "answer_with_suggest": true, "scene_type": 0,
    "is_regen": false, "is_replace": false, "resend_for_regen": false,
    "is_audio": false, "tts_switch": false, "disable_sse_cache": false,
    "click_clear_context": false, "send_message_scene": "", "collect_id": "",
    "select_text_action": "", "regen_instruction": "",
    "regen_query_id": [], "edit_query_id": []
  }
}
```

### 踩过的坑（都是实测的 710020202 `common invalid param`）

| 写法 | 结果 |
| --- | --- |
| `content_block[].content` 是 **JSON 字符串** | ❌ 710020202 |
| `content_block[].content_obj = {text}` | ❌ 被静默丢弃，模型只打招呼 |
| `content_block[].content_obj = {text_block:{text}}` | ❌ 同样被丢弃 |
| `message.content = "<json 字符串>"` / 纯文本 / `message.text` | ❌ 都被丢弃 |
| **`content_block[].content = {text_block:{text}}`** | ✅ **正确送达** |

判据不是"有没有报错"，而是**回答里有没有出现你问的内容**——被丢弃时服务端照样
回 200 + 一段"有什么可以帮你的吗"。

### 响应（SSE，和 samantha 那套完全不同）

```
data: {}                                              ← 心跳
data: {"query_list":[...],"ack_client_meta":{"conversation_id":"38458452011311362",...}}
data: {"message":{"conversation_id":"...","message_id":"...","content":"[{\"block_type\":10000}]",...}}
data: {"content":{"content_block":[{"block_type":10000,"content":{"text_block":{"text":"收到"}}}]}}
data: {"message_id":"...","patch_op":[{"patch_object":1,"patch_value":{"content_block":[{"block_type":10000,"content":{"text_block":{"text":"，"}},"is_finish":false}]}}]}
data: {"message_id":"...","patch_op":[{"patch_object":111,"patch_value":{"tts_content":"，"}}]}   ← TTS 镜像，忽略
data: {"end_type":1,"msg_finish_attr":{...}}           ← 本条消息结束
data: {"end_type":2,"answer_finish_attr":{"has_suggest":true}}
```

解析要点：

* `ack_client_meta.conversation_id` → **真会话 id**，续接时放进 `client_meta.conversation_id`；
* 首块正文在 `content.content_block`，后续增量在 `patch_op[].patch_value.content_block[]`，
  两处都要取；
* `patch_object`：`1` = 正文块，`111` = TTS 文本（丢弃），`50` = ext 元数据；
* 结束信号是 `end_type: 1`（不是 `[DONE]`）。

### 多轮：必须重放历史（已实测）

**`conversation_id` 不够。** 只带 `conversation_id` 续接时，模型会当全新对话——
直接问它"我前面问了什么"，它会答"看不到更早的问题记录"。试过都不行：

| 尝试 | 结果 |
| --- | --- |
| 只传 `conversation_id` | ❌ 无记忆 |
| 沿用同一个 `local_conversation_id` | ❌ 无记忆 |
| 补 `last_section_id` + `last_message_index`（从 `/im/conversation/info` 取） | ❌ 无记忆 |

**可行的做法是把历史整条放进 `messages`**：

```jsonc
"messages": [
  {"local_message_id": "…", "content_block": [{"block_type":10000,
     "content":{"text_block":{"text":"犬夜叉的主角叫什么名字？"}}}],
   "message_status": 1},                       // 用户轮：status = 1
  {"local_message_id": "…", "content_block": [{"block_type":10000,
     "content":{"text_block":{"text":"犬夜叉"}}}],
   "message_status": 0},                       // 助手轮：status = **0**
  {"local_message_id": "…", "content_block": [{"block_type":10000,
     "content":{"text_block":{"text":"那他的哥哥叫什么名字？"}}}],
   "message_status": 1}                        // 本轮问题
]
```

实测`犬夜叉 → 那他的哥哥？`直接答出 **杀生丸**，说明历史生效。
（只放用户轮不够，助手的回答也必须带 `message_status: 0` 一起回放。）

服务端因此按 `conversation_id` 缓存对话记录并在每次请求时回放，
上限由 `DOUBAO_CONV_MAX_TURNS`（默认 20 轮）控制。

### 会话语义：服务端确实存了历史

`POST /im/conversation/info`（上行包 `{cmd, uplink_body:{get_conv_info_uplink_body:
{conversation_id}}}`）能取到会话详情——实测会话名就是 **"犬夜叉"**，
并含 `last_section_id`、`latest_index` 等字段。但这些字段对续接没有帮助，
真正生效的是上面的历史重放。

### 仍待解决：思维链

`need_deep_think: 1` 下，整条流只出现 `block_type: 10000`，**没有思考块**。
可能的方向：`option` 里还有别的开关（客户端 `ext` 上有 `use_deep_think_override`、
`reasoning_effort`、`model_item_key`、`mode_id`），或思考块只在长推理时出现。

---

本文件记录「从客户端材料里读到了什么」，以及每条事实对应到代码里的哪个位置。
所有结论都可以用仓库里的 `tools/` 脚本重新复核，**不依赖任何猜测**。

## 1. 材料

| 材料 | 位置 | 用途 |
| --- | --- | --- |
| 客户端主程序 | `app/Doubao.exe` + `app/Doubao.dll` | 原生层字符串：宿主域名、接口路径 |
| 内置网页资源 | `app/local_webcontents/biz/biz.pak` (196 MB) | **协议实现本体**：请求构造、SSE 解析、签名调用 |
| 本地页面 | `app/local_webcontents/apps/entry-main/main.js` | 桌面壳逻辑（无接口常量） |
| 版本元数据 | `app/manifest.json`, `local_webcontents/biz/env.json` | `version/channel/chromium_version/runtime_version` |
| 语言/模型资源 | `locales/`, `model/`, `RTCSDK_RES/` | 与本项目无关（IM/音视频） |

`biz.pak` 不是 Chromium 的 `.pak`：头 12 字节 + `(u16 id, u32 offset)` 表，条目多数是 gzip 的 JS。
`tools/extract_assets.py` 会把它解成 9,558 个 JS。客户端里那套「签名 SDK」就在其中。

## 2. 关键结论

### 2.1 客户端就是同一套 Web 协议

原生层字符串里能直接看到：

```
https://www.doubao.com/samantha/...      /alice/...      /top/v1 ...
```

也就是说**桌面端没有独立的私有网关**，它仍然是 Chromium 壳 + `www.doubao.com` 的 HTTP/SSE 接口。
差别只在**请求指纹**和**签名来源**——而这正是本项目利用的部分。

### 2.2 对话端点与参数（`biz.pak` 条目 `e07207`）

```
POST https://www.doubao.com/samantha/chat/completion
Content-Type: application/json
Agw-Js-Conv: str

?aid=497858&real_aid=497858&device_platform=web&pkg_type=...&version_code=20800
&device_id=<19位>&web_id=0&is_new_user=0&region=cn&sys_region=cn
&samantha_web=1&use-olympus-account=1&tea_uuid=<device_id>
&pc_version=2.37.18&runtime_version=<推导值>&runtime=local_web
```

桌面端独有的标记（`getCommonParams`，条目 `e08577`）：

```
doubao_device_platform=pc&doubao_pc_version=2.37.18
&client_platform=pc_client&chromium_version=147.0.7727.149
&channel=1001&fp=verify_<device_id>
```

`runtime_version` 由 `biz/env.json` 的 `ScmProductionVersion=1.0.10.4464` 按客户端公式变换：

```js
p = "1.0.10.4464".split(".")      // ["1","0","10","4464"]
q = p[3].padStart(4,"0")          // "4464"
`${Number(p[2])+1}.${Number(q.slice(0,2))}.${Number(q.slice(2))}`  // "11.44.64"
```

→ 代码：`doubao_client/params.py`（每个常量都标注了出处）。

### 2.3 请求体

```jsonc
{
  "messages": [
    { "content": "{\"text\":\"...\"}", "content_type": 2001, "attachments": [], "references": [] }
  ],
  "completion_option": {
    "use_deep_think": false, "use_auto_cot": false,
    "need_create_conversation": true, "launch_stage": 1,
    "memory_type": 2, "with_suggest": true, ...
  },
  "evaluate_option": { "web_ab_params": "" },
  "local_conversation_id": "<ms>_<uuid>",
  "local_message_id": "<ms>_<uuid>"
}
```

模式切换（客户端三档）：

| 模式 | `use_deep_think` | `use_auto_cot` |
| --- | --- | --- |
| 快速 | false | false |
| 思考 | true | false |
| 专家 | true | true |

→ 代码：`doubao_client/protocol.py: chat_body / deep_think_flags`。

### 2.4 签名：客户端自带的 `webmssdk`

`biz.pak` 里有一个条目定义了 `window.byted_acrawler`——字节的 `webmssdk`（混淆过的 JS 虚拟机）。
它导出的方法（实测）：`frontierSign, getReferer, init, isWebmssdk, report, setConfig, setTTWebid, setTTWebidV2, setTTWid, setUserMode`。

客户端自己是这样用的（条目 `e08577`，偏移约 42430）：

```js
const stub = md5(`device_platform=${dp}&version_code=${vc}&access_key=${ak}`
               + `&fpid=${fpid}&aid=${aid}&ttwid=${ttwid}`);
const xb = window.byted_acrawler.frontierSign({ "X-MS-STUB": stub })["X-Bogus"];
// 随请求发送 X-Bogus + X-MS-STUB + referer
```

**这一点是"能用客户端材料"的关键**：旧方案（doubao2api）必须在真浏览器里打 `fetch` 钩子，
才能让页面的 a_bogus 注入生效；而我们把客户端自带的这套 SDK 原样放进 jsdom 里跑，
就能在纯 Python/Node 进程里拿到签名，**不需要 Chromium、不需要 Playwright、不需要 noVNC**。

→ 代码：`signer/`（Node 侧车，jsdom 跑 SDK）+ `doubao_client/signer.py`（Python 侧客户端）。

### 2.5 流式响应

SSE 帧形如：

```
data: {"event_data":"<json>","event_id":"3","event_type":2001}
```

| `event_type` | 含义 |
| --- | --- |
| 1 | 心跳 |
| 2001 | CMPL 增量 |
| 2002 | ACK（带 `conversation_id`）|
| 2003 | FIN 结束 |
| 2005 | ERR（`{"code":710022002,...}`）|
| 2010 | VERBOSE（路由/模型元数据）|

`event_data` 解析后取 `message.content`，它本身又是 **JSON 字符串**：

```jsonc
{ "message": { "content_type": 2001, "content": "{\"text\":\"你好\"}", "conversation_id": "..." },
  "is_delta": true }
```

`content_type` 决定增量落在哪个通道：

| `content_type` | 通道 |
| --- | --- |
| 2001 / 10000 | 正文 |
| 10040 / 2008 | 思维链 |
| 2021 | 视频结果 |

→ 代码：`doubao_client/protocol.py: decode_event / iter_sse_frames`（测试见 `tests/test_protocol.py`，
其中一条用例直接用了线上抓到的风控帧）。

### 2.6 身份：`ttwid` 就是匿名身份（实测）

三种状态都实测过，结论和直觉相反——**不登录也能对话**：

| 请求 | 上游响应 |
| --- | --- |
| 无签名、有 `ttwid` | `event_type=2005, code=710022002`（风控拦截） |
| 有签名、无 `ttwid` | `code=710012000 Invalid User ID` |
| 有签名、有 `ttwid`（`GET /chat/` 下发的那种） | ✅ 正常 SSE，出真实回答 |
| 有签名、有 `ttwid`、但短时间连发 | `710022002`（突发冷却，换 `device_id` 也不解，判为按 IP） |

两个坑：

1. `ttwid` 必须是 **doubao 自己**下发的（`GET https://www.doubao.com/chat/` 的 `Set-Cookie`）。
   `ttwid.bytedance.com/ttwid/union/register/` 发的 ttwid 拿不到对话权限，会一直 `Invalid User ID`。
   → `client.bootstrap()` 因此优先走 `/chat/`。
2. `ttwid` 在签名里参与 md5 原像，必须**按 Cookie 里的原样**（`1%7C…`，不要解码）传给签名侧车，
   否则签名和 Cookie 对不上。

`sessionid` 的作用不是"能不能用"，而是"用谁的账号"：多轮续接、思维链、历史、额度都跟它走。
匿名态下 ACK 返回 `conversation_id=0`，`use_deep_think=true` 也没有观察到 `10040` 思维块。

## 3. 还没吃透的部分

| 项 | 现状 |
| --- | --- |
| 思维链 | 请求侧已按客户端发 `use_deep_think/use_auto_cot`；**匿名态未观测到 `10040` 块**，需登录后复核是"参数不对"还是"匿名不给" |
| `a_bogus` | 该 SDK 版本只暴露 `frontierSign`（X-Bogus），不会自动给 XHR 打 `a_bogus`（见 `lab/t2.js` 实验）。当前按 X-Bogus 走，已被上游接受，说明对话端点不强制 `a_bogus`。 |
| 多轮续接 | 匿名态 `conversation_id=0`；请求侧已实现 `conversation_id` 透传，登录后应可直接用 |
| 图片/文件上传 | 走 `/alice/resource/prepare_upload` → `/top/v1`（ImageX，AWS SigV4）→ TOS → commit。已在路线图，未接。 |
| 图片/视频/音乐生成 | 同一 `/samantha/chat/completion`，用不同 `content_type`（2010/2021/2005）；payload 结构已记录，未接。 |
| 桌面端专有 agent 能力 | `pip_main.exe`（"豆包操作电脑"）、`sdks/aha_cua`、`task-mode-resource`（browser_use / computer_use）、`mcp_helper.dll`；这些是插件式自动化能力，接口面尚未定位。 |

## 4. 复核方法

```powershell
# 1) 重新解包 biz.pak 并挑出签名 SDK
python tools\extract_assets.py --list

# 2) 单独验证签名侧车
python -m doubao_client sign --ttwid "1%7Ctest"
node signer\selftest.js

# 3) 验证传输层（未登录时应判为 NOT LOGGED IN 而不是 RISK CONTROL）
python tools\verify_live.py

# 4) 离线单测（不联网）
python -m unittest discover -s tests
```
