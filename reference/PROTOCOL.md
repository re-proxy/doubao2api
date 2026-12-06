# 协议与传输层（实测记录）

> 本文取代已损坏的 `docs/`（原目录在文件系统层面损坏，无法读取或删除）。
> 内容按已验证的事实重写，每条都标注依据。

## 0. 登录：混淆层已完全破解，卡在「应用白名单」

### 已 100% 确认的（含 SDK 自证）

**1. 请求体混淆算法** —— 直接用客户端 SDK 跑出来的结果核对过：

```js
// 模块 lO 的 MF（encryptParams 的真实实现）
MF({mobile:"13800000000", type:7}, ["mobile","type"])
→ {"mix_mode":1, "mobile":"34363d3535353535353535", "type":"32", "fixed_mix_mode":1}
```

```js
// 混淆函数 i()：UTF-8 字节 → 每字节 XOR 5 → 十六进制
obfuscate("1")           = "34"        (0x31 ^ 5)
obfuscate("137")         = "343632"
```

我的 Python 实现（`doubao_client/passport_mix.py`）输出**逐字节一致**。
10 个测试 + 往返验证。

**2. 请求头与参数** —— 从 transport factory `uG` 读出：

```js
axios.create({ withCredentials: true,
               xsrfCookieName: "passport_csrf_token",
               xsrfHeaderName: "x-tt-passport-csrf-token",
               baseURL: host })

// 拦截器 A：每个请求加
Content-Type: application/x-www-form-urlencoded
Accept: application/json, text/javascript
x-tt-passport-csrf-token: <cookie>

// 拦截器 B：query 永远带上
{ passport_jssdk_version: "5.4.1",     // 注意不是 5.1.3（我先前用错）
  passport_jssdk_type: "lite",
  is_from_ttaccountsdk: 1,
  aid, language, account_app_language }
```

**3. 三张路由表 = 三个不同服务**（这就是一直撞墙的原因）：

| 表 | 路径 | 服务 |
| --- | --- | --- |
| `P0.SEND_MOBILE_CODE` | `/passport/aff/web/mobile/send_code/` | 联盟/商业化 |
| `oO.SEND_MOBILE_CODE` | `/passport/mobile/send_code/` | 应用内（`sendCodeInApp`） |
| **`x8.MOBILE_CODE_URL`** | **`/passport/send_activation_code/`** | **web 登录（模块 `J0h`，手机号+短信弹窗）** |

模块 `J0h` 的 login 类原文：

```js
baseSendMobileCode(e) {
  let { mobile, type, ...o } = e,
      s = MF({ mobile, type, ...o }, ["mobile", "type"]);
  return this.request({ url: n.x8.MOBILE_CODE_URL, method: "POST", data: s });
}
```

**4. SDK 可执行性** —— 已能在 jsdom 里加载并实例化：
`signer/vendor/webmssdk.js`（签名，SDK 强制要求）+
`bizpak/e00092_94.js`（passport，217 KB）→ 模板块表 → `SVJ.A`（class uQ）。
`x8.MOBILE_CODE_URL`、`MF` 都能读出来。

### 当前卡点：`16 该应用无权限`

| 路径 | 混淆体 + 完整头参 | 结果 |
| --- | --- | --- |
| `/passport/send_activation_code/` | ✅ | `16 该应用无权限` |
| `/passport/web/send_code/` | ✅ | `1003 手机号错误` |
| `/passport/aff/web/mobile/send_code/` | ✅ | `4 参数错误` |

三条路径分别返回三个不同错误，说明**参数层已经全对**，卡在**应用身份**：
`x8` 那组接口要的是 web 应用的 aid，而我们用的是客户端 `497858`。

### 下一步（明确的两条）

1. **试 web 端的 aid**：`x8` 表属于网页登录，它的 aid 可能不是 497858。
   在 `duiba.com` 登录页的 JS 里能找到（或从 `passport_jssdk` 的 `aid` 参数看）。
2. **让 SDK 自己发**：`signer/passport_real.js` 已能实例化 `SVJ.A`，但子服务
   （`password` / `login`）是在插件数组里 `new n({init, request}).init()` 挂上去的，
   需要补齐插件列表才能调到 `sendCode`。



**进展顺序**（每一层都是实测推出来的）：

| 阶段 | 发现 | 错误码 |
| --- | --- | --- |
| 1 | 猜的路径全错（`/passport/web/sms/send_code/` 等不存在） | `16 该应用无权限` |
| 2 | 从 SDK 模块表取出真表：`/passport/web/send_code/`、`/passport/aff/web/mobile/send_code/` | `1003 手机号错误` |
| 3 | 表单编码（`x-www-form-urlencoded`）走另一条路径 | `3052 error` / `4 参数错误` |
| 4 | **找到 `encryptParams` 的真实实现** | 见下 |

### 关键：请求体是混淆过的

`encryptParams`（模块 `lO` 的 `MF`）在发布构建里**不是恒等函数**——基类那个
`(e,t)=>e` 只是默认值，`createPassportSDK()` 会用真实现覆盖它：

```js
MF: (e, t) => {
  let n = 0, o = 0;
  let s = { mix_mode: n, ...e };
  for (key of t) {                       // t = ["mobile","type"]
    if (s[key] !== undefined) { n |= 1; o |= 1; s[key] = i(s[key]); }
  }
  s.mix_mode = n;                        // 1
  s.fixed_mix_mode = o;                  // 1
  return s;
}
```

而 `i()`（混淆函数）是：

```js
i = e => {
  r = UTF8字节(e);
  for each byte: t.push((5 ^ byte).toString(16));   // 每字节 XOR 5，转 hex
  return t.join("");
}
```

**这是简单可逆混淆，不是真加密**。已实现为 `doubao_client/passport_mix.py`：

```python
obfuscate("1")           -> "34"        # 0x31 ^ 5 = 0x34
obfuscate("13800138000") -> "34363d353534363d353535"
deobfuscate(...)         -> 原值（往返已验证）
send_code_body("13800138000")
  -> {"mix_mode": 1, "mobile": "3436…", "type": "32", "fixed_mix_mode": 1}
```

10 个单元测试（`tests/test_passport_mix.py`），算法已逐字节核对。

### 还没打通的点（如实记录）

带上混淆体后仍然 `1003`（web 路径）/ `4`（aff 路径）。说明还差一样东西，
候选：

1. `mix_mode` 的类型（数字 `1` vs 字符串 `"1"`）；
2. `type` 是否也该混淆（客户端 `t` 列表确实包含 `"type"`，但也可能不同路由传不同列表）；
3. jssdk 的签名 `sign`/`qs`（`vl()` 里有 `sha256(排序参数 & app_key=…)`，
   但需要 `appKey`，当前配置为空所以可能跳过）。

**验证这三点的唯一可靠办法**：让客户端 SDK 自己发请求并抓下来。
`tools/probe_capture.py` + `signer/passport_capture.js` 已搭好
（劫持 `XMLHttpRequest`/`fetch` 截获出站请求），但卡在 SDK 类实例化
（`QV` 需要先初始化内部依赖，`MF` 是 getter 取不到值）。

### 另一条已验证可行的路

**Cookie 导入**完全可用（`python -m doubao_client login --cookie-file curl.txt`），
四种格式都支持，不依赖短信流程。如果只是要用起来，这条没有阻塞。

---



**结论：`POST /passport/web/send_code/`，body `{mobile, type: 7}`。**

### 怎么确定的（不是猜的）

`biz.pak` 条目 `e00092_94.js`（217 KB）是完整的 passport SDK。它在 jsdom 里
**能直接执行**（`node signer/passport_load.js` → `eval: ok`，并安装
`rspackChunkapp_flow_desktop_framework` 模块表）。通过模块表取出路由模块 `sR`，
源码第一行就是：

```js
let n="/passport/web", i="/passport/mobile", o="/passport/aff/web",
    s = { SEND_MOBILE_CODE:`${n}/send_code/`,        // ← 主表，桌面端用这个
          SMS_LOGIN:`${n}/sms_login/`,
          CHECK_MOBILE_CODE:`${n}/mobile/check_code/`,
          VERIFY_MOBILE_CODE:`${n}/validate_code/`,
          SMS_LOGIN_ONLY:`${n}/sms_login_only/`,
          SMS_LOGIN_CONTINUE:`${n}/sms_login_continue/`,
          CHECK_LOGIN:"/passport/account/info/v2/", ... }
```

同一个模块里还有两张表（`s` 之外的 `a`/`u`），base 分别是
`/passport/aff/web` 和 `/passport/mobile` —— 我一开始读错了表，所以走了弯路。

### 实测证据链（错误码逐级变化）

| 试的路径 | 返回 | 含义 |
| --- | --- | --- |
| `/passport/mobile/send_code/v1/` | `16 该应用无权限` | 路由不对，被应用白名单挡下 |
| `/passport/send_activation_code/` | `16 该应用无权限` | 同上（x8 表，桌面端不走） |
| `/passport/aff/web/mobile/send_code/` | `4 参数错误` | 路由通过，缺字段（其实读错表） |
| **`/passport/web/send_code/`** | **`1003 手机号错误`** | **路由与参数全对**，只是号码是假的 |
| `/passport/web/validate_code/` | `1017 校验码不能为空` | 同上 |
| `/passport/web/sms_login/` | `1002 手机号为空` | 同上 |

判据：**业务级错误码（1002/1003/1017）出现，说明已经进到业务校验**，
路由、应用身份、参数都正确。

### `type` 取值

| type | 用途 |
| --- | --- |
| **7** | 登录发码 / 短信登录（桌面端弹窗） |
| 34 | 未登录发码（注册） |
| 1 | 手机号校验 |

### 实现

`doubao_client/sms_login.py`（route + type 常量 + 错误码到 hint 的映射）：

```powershell
python -m doubao_client login --sms 138xxxxxxxx          # 发码
python -m doubao_client login --sms 138xxxxxxxx --code 123456   # 完整登录
```

前提：**必须用真实手机号**。假号码会如实返回 `1003 手机号错误`。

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
