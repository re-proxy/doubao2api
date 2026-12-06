# 协议与传输层（实测记录）

> 本文取代已损坏的 `docs/`（原目录在文件系统层面损坏，无法读取或删除）。
> 内容按已验证的事实重写，每条都标注依据。

## 0. 桌面端登录到底打哪个接口

链路（从 `bizpak` 条目 `e00092_94.js` 读出）：

```
桌面登录弹窗 → getFlowAccount().passportApi.sendCode(mobile)
            → P0.SEND_MOBILE_CODE            (type = 7)
            → `${o}/mobile/send_code/`  where o = "/passport/aff/web"
            最终：POST /passport/aff/web/mobile/send_code/
```

同一个模块里有两张表，由两个 base 变量拼出来：

```js
i = "/passport/mobile"      // oO 表：sendCodeInApp / notLoginSendCode
o = "/passport/aff/web"     // P0 表：sendCode / smsLogin ← 桌面端走这个

P0 = { SEND_MOBILE_CODE:`${o}/mobile/send_code/`,
       SMS_LOGIN:`${o}/mobile/sms_login/`,
       CHECK_MOBILE_CODE:`${o}/mobile/check_code/`,
       PWD_LOGIN:`${o}/user/login/`, ... }

oO = { SEND_MOBILE_CODE:`${i}/send_code/`,
       CHECK_MOBILE_CODE:`${i}/check_code/`,
       BIND_WITH_MOBILE_LOGIN:"/passport/auth/bind_with_mobile_login/",
       AUTH_LOGIN:"/passport/auth/login/" }
```

`type` 取值（三种流程，选错就走错分支）：

| type | 用途 | 客户端方法 |
| --- | --- | --- |
| **7** | 登录发码 / 短信登录 | `sendCode` / `smsLogin`（**桌面端**） |
| 34 | 未登录发码 / 校验 | `notLoginSendCode` / `notLoginValidateMobile` |
| 1 | 手机号校验 | `sendMobileCode` / `verifyMobile` |

`encryptParams` 在已发布构建里是**恒等函数**（`this.encryptParams = (e, t) => e`），
所以没有加密层要复刻。

### 实测：两种错误码是两个层级

| 请求 | 返回 |
| --- | --- |
| `POST /passport/aff/web/mobile/send_code/`（type 7，8 种 body 形状） | **4 参数错误** |
| `POST /passport/mobile/send_code[/v1]/`（type 7） | 16 该应用无权限 |
| `POST /passport/send_activation_code/`（x8 表，桌面端不走） | 16 该应用无权限 |

* `4 参数错误` → **路由和应用身份都通过了**，只差某个 body 字段；
* `16 该应用无权限` → 被应用白名单挡在参数校验之前。

试过 8 种 body：平铺、`params`、`data`、`phone`、`mobile_number`，
以及加 `is6Digits` / `service` / `next` —— 全是 `4`。
说明缺的是**某个必需字段**，不是形状问题。

**下一步**：在桌面客户端点一次「手机号登录 → 获取验证码」，
抓 `/passport/aff/web/mobile/send_code/` 的 body。网页版抓不到（它走另一套）。

---

## 1. 两条通道，独立限流

| 通道 | 形态 | 状态 |
| --- | --- | --- |
| 通用 IM 包 | `POST /im/*`，body `{cmd:<数字>, uplink_body:{<key>:payload}, sequence_id, channel:2, version:"1"}` | ✅ 可用 |
| AI 对话流 | `POST /chat/completion`（同步）、`/chat/async/chunk_stream`（异步） | ⚠️ 被限流 `710022004` |

**这是"网页能聊、脚本不行"的真正原因**：只有 AI 生成那条路径被拦，不是账号被封。

### 复现 IM 通道的两个必要条件（都踩过）

```http
Content-Type: application/json; encoding=utf-8    ← 少 encoding= 就报 712012002 不支持编码类型
{"cmd": 1110, ...}                                ← cmd 必须是命令号，传 0 报同一个错
```

### 实测通过的调用

```jsonc
// 会话详情
{"cmd":1110,"uplink_body":{"get_conv_info_uplink_body":{"conversation_id":"…"}},
 "sequence_id":"<uuid>","channel":2,"version":"1"}
// -> status_code 0，返回 conversation_info（name / last_section_id / latest_index）

// 消息链
{"cmd":3100,"uplink_body":{"pull_singe_chain_uplink_body":{"conversation_id":"…"}}}

// 项目列表
{"cmd":4605,"uplink_body":{"list_projects_uplink_body":{"limit":20,"sort_type":1}}}
```

路径清单用 `tools/probe_im_paths.py` 从 bundle 直接抽（49 条），不要猜。
`cmd` 有时在 bundle 里是常量引用（`n.FE.PULL_...`），需去 `improto.proto` 的
`enum Command` 查数值。

### IM 通道里没有"发给 AI"的命令

`/im/message/*` 只有读、反馈、中断、重新生成、限流查询。
**AI 生成只能走 `/chat/completion`。**

---

## 2. 流代际（proto_version）是运行时协商的

客户端先发请求，再看流里的 `VERSION` 事件切换解码器：

| 值 | 名称 | 含义 |
| --- | --- | --- |
| 0 | `VERSION_UNKNOWN` | 未知 |
| 1 | `VERSION_NORAML` | 纯文本增量（客户端自己也把 NORMAL 拼成 NORAML） |
| 2 | `VERSION_BLOCK` | **块列表** |

`proto_version=1` 只有文本流，所以**永远看不到思考块**；`2` 才带类型。

### 块级协议

```jsonc
{"blocks": [{
   "id": "<block id>", "content_type": 10000,
   "content": "{\"text_block\":{\"text\":\"…\"}}",   // 字符串，客户端 parse 成 content_obj
   "pid": "<parent>", "meta_infos": [...],
   "reset": false, "is_finish": false, "deleted": false
}]}
```

合并规则：`reset` 替换同 id、`is_finish` 收尾、`deleted` 删除、否则按 id **追加**。

已知 `content_type`：10000 正文、10040 思考、10025 搜索、10052 附件、2002 推荐。

**思维链一直没出现的原因就在这里**：思考和正文是同一个流里的不同类型，
而我用 v1 解码器，把它们当正文或丢了。

实现：`doubao_client/block_protocol.py`（`parse_blocks` / `MessageAssembler` /
`decode_block_frame`），`client.chat_stream(proto_version=2)` 并自动跟随 VERSION 事件。

**未验证**：账户被限流，这三条还没对真服务器确认——
服务端是否接受请求体里的 `proto_version: 2`、块事件外层键是否就是 `blocks`、
思考块是否真用 10040。`tools/probe_v2.py` 就是用来一次性确认的。

---

## 3. 对话请求体的正确形状（已验证）

```jsonc
messages[0].content_block = [{
  "block_type": 10000,
  "content": {"text_block": {"text": "问题"}}
}]
```

错误的写法（**都会被静默丢弃，服务端照样回 200 并答非所问**）：

| 写法 | 结果 |
| --- | --- |
| `content` 是 JSON 字符串 | ❌ `710020202` |
| `content_obj = {text}` | ❌ 被丢弃 |
| `content_obj = {text_block:{text}}` | ❌ 被丢弃 |
| `message.content` / `message.text` | ❌ 被丢弃 |
| **`content = {text_block:{text}}`** | ✅ 正确 |

判据不是"有没有报错"，而是回答里有没有你问的内容。

## 4. 多轮：必须重放历史

光传 `conversation_id` 不行（实测：直接问它"我前面问了什么"，它答看不到）。
沿用同一个 `local_conversation_id`、补 `last_section_id`/`last_message_index` 也不行。

可行做法：**把历史整条放进 `messages`**，助手轮 `message_status: 0`，用户轮 `1`。
实测 `犬夜叉 → 那他的哥哥？` 直接答出「杀生丸」。

服务端因此按 `conversation_id` 缓存并回放（`doubao_client/transcripts.py`，落盘持久化）。

## 5. 底层 protobuf

`app/pb_server.desc` 可导出成 `.proto`：

```powershell
python tools\recon\pb_dump.py app\pb_server.desc --file improto --out build\proto
```

```proto
message Packet {
  string sid = 1;  PayloadType payload_type = 2;  Command cmd = 3;
  uint32 status = 4;  bytes payload = 5;  string cid = 6;
  PipeEntity pipe_entity = 7;  repeated VersionPayload version_payloads = 8;
  uint32 wait_retry_interval = 10;  int32 command = 11;  uint64 cursor = 12;
}
enum Command { ... }   // 2731 个命令
```
