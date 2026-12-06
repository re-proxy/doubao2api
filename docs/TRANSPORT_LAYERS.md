# 客户端底层协议（比对话路由更下层）

> 修正一个之前的误判：`/chat/completion` **不是**网页路由，它就在客户端的
> `im-sdk` 里（`../../im-sdk/api/src/utils/im-gateway.ts` 旁边），是客户端自己用的通道。
> 本文记录它下面那一层：**流代际协商**与**块级协议**。

## 0. 桌面端登录到底打哪个接口（已从代码定位）

之前猜过 `/passport/web/*`、`/passport/send_activation_code/`、`/passport/mobile/send_code/v1/`，
**都不是桌面端走的路**。真正的链路是：

```
桌面登录弹窗 → getFlowAccount().passportApi.sendCode(mobile)
            → P0.SEND_MOBILE_CODE            (type = 7)
            → `${o}/mobile/send_code/`  where o = "/passport/aff/web"
            最终：POST /passport/aff/web/mobile/send_code/
```

依据（`bizpak` 条目 `e00092_94.js`）：

```js
// 两张表，两个 base
i = "/passport/mobile";              // oO 表（sendCodeInApp 用）
o = "/passport/aff/web";             // P0 表（sendCode 用，桌面端走这个）

a = {  // P0
  SEND_MOBILE_CODE: `${o}/mobile/send_code/`,
  SMS_LOGIN:        `${o}/mobile/sms_login/`,
  CHECK_MOBILE_CODE:`${o}/mobile/check_code/`,
  PWD_LOGIN:        `${o}/user/login/`,
  ...
}
u = {  // oO
  SEND_MOBILE_CODE: `${i}/send_code/`,
  CHECK_MOBILE_CODE:`${i}/check_code/`,
  BIND_WITH_MOBILE_LOGIN: "/passport/auth/bind_with_mobile_login/",
  AUTH_LOGIN: "/passport/auth/login/",
}
```

`type` 取值（同一文件，三个不同流程）：

| type | 用途 | 方法名 |
| --- | --- | --- |
| **7** | 登录发码 / 短信登录 | `sendCode` / `smsLogin`（**桌面端用这个**） |
| 34 | 未登录发码 / 校验 | `notLoginSendCode` / `notLoginValidateMobile` |
| 1 | 手机号校验 | `sendMobileCode` / `verifyMobile` |

`encryptParams` 在**已发布的构建里是恒等函数**：
`this.encryptParams = (e, t) => e`，所以没有加密层需要复刻。

### 实测结果（这就是当前的卡点）

| 请求 | 返回 |
| --- | --- |
| `POST /passport/aff/web/mobile/send_code/`（type 7，带/不带 mobile、8 种 body 形状） | **4 参数错误** |
| `POST /passport/mobile/send_code/`（type 7） | 16 该应用无权限 |
| `POST /passport/mobile/send_code/v1/`（type 7） | 16 该应用无权限 |
| `POST /passport/send_activation_code/`（x8 表，非桌面端） | 16 该应用无权限 |

关键判断：**`4 参数错误` 与 `16 该应用无权限` 是不同层级**。

* `aff` 路径能进入参数校验 → **路由与应用身份都对了**，只是 body 还缺东西；
* 其余路径直接被应用白名单挡下 → 路由不是桌面端那条。

我试过 8 种 body 形状（平铺 / `params` / `data` / `phone` / `mobile_number` /
加 `is6Digits` / `service` / `next`）都是 `4`，说明缺的是**某个必需字段**，
而不是形状。最可能的是 passport SDK 在发送前注入的字段（`aid` 之外的
`iid`/`did`、或 `verify_ticket`）。

### 下一步（需要一次抓包）

在**桌面客户端**里点一次"手机号登录 → 获取验证码"，抓
`/passport/aff/web/mobile/send_code/` 这个请求的 body，就能直接看到缺哪个字段。
网页版抓不到这条（网页走的是另一套）。



| 通道 | 形态 | 用途 | 实测 |
| --- | --- | --- | --- |
| 通用 IM 包 | `POST /im/*`，body `{cmd:<数字>, uplink_body:{<key>:payload}, sequence_id, channel:2, version:"1"}` | 会话、消息链、项目、已读等 | ✅ **可用**（见下） |
| AI 对话流 | `POST /chat/completion`（同步）、`POST /chat/async/chunk_stream`（异步续流） | 模型输出，必须流式 | ⚠️ 被限流 |

**两条通道的限流是独立的**：IM 通道现在正常返回，`/chat/completion` 一直
`710022004`。这解释了"网页能聊、脚本不行"——不是账号被封，是**这条调用路径**
（以及它的频率）被单独拦。

### 复现成功的两个必要条件（都是踩出来的）

```
Content-Type: application/json; encoding=utf-8      ← 少了 encoding= 就 712012002 不支持编码类型
{"cmd": 1110, ...}                                  ← cmd 必须是数字，传 0 同样 712012002
```

`cmd` 是服务端分发/解码的依据；`encoding=` 决定 body 编解码器。两个错了报同一个码。

### 实测通过的调用

```jsonc
// POST /im/conversation/info   cmd=1110
{"cmd":1110,"uplink_body":{"get_conv_info_uplink_body":{"conversation_id":"38458596310568194"}},
 "sequence_id":"<uuid>","channel":2,"version":"1"}
// -> status_code 0，返回 conversation_info（含 name / last_section_id / latest_index / messages）

// POST /im/chain/single   cmd=3100
{"cmd":3100,"uplink_body":{"pull_singe_chain_uplink_body":{"conversation_id":"…","limit":20}}, …}
// -> status_code 0，pull_singe_chain_downlink_body.messages

// POST /im/project/list   cmd=4605  （你导出的 cURL 用的就是它）
```

路径清单可用 `tools/probe_im_paths.py` 从 bundle 里直接抽出来（49 条），
不用猜。注意 `cmd` 有些在 bundle 里是常量引用（如 `n.FE.PULL_...`），
需要去 `improto.proto` 的 `enum Command` 里查具体数值。

### IM 通道里没有"发给 AI"的命令

`/im/message/*` 只有读、反馈、中断、重新生成、限流查询，**没有 send-to-model**。
这证实了架构：**AI 生成只能走 `/chat/completion`**，IM 通道负责会话与消息链。
所以想绕开限流去"从 IM 发对话"是行不通的；但用 IM 读历史、查状态完全可行。

## 2. 关键：流代际（proto_version）是运行时协商的

**协议定义在客户端自带的 protobuf 里**：`app/pb_server.desc`、`app/pb.desc`。
用 `tools/recon/pb_dump.py` 可导出成 `.proto`：

```powershell
python tools\recon\pb_dump.py app\pb_server.desc --file improto --out build\proto
```

`improto.proto` 里是底层信封：

```proto
message Packet {
  string sid = 1;  PayloadType payload_type = 2;  Command cmd = 3;
  uint32 status = 4;  bytes payload = 5;  string cid = 6;
  PipeEntity pipe_entity = 7;  repeated VersionPayload version_payloads = 8;
  uint32 wait_retry_interval = 10;  int32 command = 11;  uint64 cursor = 12;
}
enum Command { ... }   // 2731 个命令
```

命令表很大（`PUT_CHAT`、`PUSH_MESSAGES`、`PATCH_MESSAGE`、`SYNC_PACKETS`…），
其中 `command = 15` 专门用于浏览器操作（见 `AUTOMATION_SURFACE.md`）。

## 2. 关键：流代际（proto_version）是运行时协商的

客户端**不是**固定说一种格式。它先发请求，然后看流里的 `VERSION` 事件，
再用 `proto_version` 切换解码器：

```js
case y.Bx.VERSION: {
  let t = JSON.parse(event_data);
  e.setVersion(t);                                   // pipe manager
  store.updateSamanthaChatTaskProtoVersion(mid, t.proto_version);
}
```

取值（bundle 内 `cJ` 模块导出 `fI`）：

| 值 | 名称 | 含义 |
| --- | --- | --- |
| 0 | `VERSION_UNKNOWN` | 未知 |
| 1 | `VERSION_NORAML` | 纯文本增量（注意客户端自己也把 NORMAL 拼成 NORAML） |
| 2 | `VERSION_BLOCK` | **块列表** |

`proto_version=1` 就是我一直用的模式：只有一个文本流，所以**永远看不到思考块**。
`2` 才是带类型的块流。

## 3. 块级协议（proto_version = 2）

流里的每个 BLOCKLIST 事件是一批块：

```jsonc
{"blocks": [{
   "id": "<block id>",
   "content_type": 10000,                 // 块类型，见下
   "content": "{\"text_block\":{\"text\":\"…\"}}",   // 字符串，客户端 parse 成 content_obj
   "pid": "<parent block>",
   "meta_infos": [...],
   "reset": false,        // 1 = 整体替换
   "is_finish": false,    // 1 = 该块结束
   "deleted": false       // 1 = 删除该块
}]}
```

客户端落库时把它归一成：

```js
{ is_delta: true, id, content_type, content_obj: JSON.parse(content),
  meta_infos, parent_id: pid, reset_block: reset,
  finish_block: is_finish, delete_block: deleted }
```

合并规则（`mergeContentBlock`）：

* `reset_block` → 用新块替换同 id 的旧块；
* `finish_block` → 该块收尾，不再追加；
* `delete_block` → 移除该块；
* 否则按同 id **追加**（文本累加）。

**这就是为什么"思维链没出现"**：思考、搜索、推荐、附件都是同一个流里的
**不同 `content_type`**，不是缺失——只是我用的是 v1 解码器，把它们全都当正文或丢了。

已知的 `content_type`：

| 值 | 含义 |
| --- | --- |
| 10000 | 正文文本 |
| 10040 | 思考（思维链） |
| 10025 | 搜索结果 |
| 10052 | 附件 |
| 2002 | 推荐问题 |

> 注意：上面这些是**块级**的类型枚举，和旧 `/samantha` 协议的
> `content_type`（2001/2008/2010/2021…）是两套东西，不要混用。

## 4. 已实现

`doubao_client/block_protocol.py`：

* `parse_blocks(frame)` —— 容忍嵌套/字符串载荷，归一成 `Block`；
* `MessageAssembler` —— 按 id 合并，正确处理 reset/finish/delete 与增量；
* `decode_block_frame(frame, version)` —— 输出 `.text` / `.think` / `.block_types`；
* `ProtoVersion` / `BlockType` 枚举。

`client.chat_stream(..., proto_version=2)` 会带上该选项，并**自动跟随服务端
VERSION 事件**切换解码器；块模式下产出 `BlockDelta`（带 `.think`）。

测试：`tests/test_block_protocol.py`（14 个用例，覆盖合并语义与解码）。

## 5. 未验证的部分（诚实说明）

**缺少实盘验证**：账户当前被限流（`710022004`），`tools/probe_v2.py` 跑不通。
所以以下都是**基于代码的正确推断，尚未对真服务器验证**：

* 服务端是否接受请求体里的 `proto_version: 2`；
* 真实的块事件是否就是 `{"blocks": [...]}` 这个外层键（也可能包在 `event_data` 里）；
* 思考块用的是 10040 还是别的类型。

等账号恢复，跑 `python tools\probe_v2.py` 即可一次性确认这三点。
