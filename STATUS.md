# 状态记录

> 快照时间：**2026-12-05 22:25 (+08)** ｜ 目标部署形态：**远程 Docker / 无头 Linux**
> 本文件用于跨会话接力：先读这里，再读 `README.md` 与 `reference/PROTOCOL.md`。

## 重大更正：主端点是 `/chat/completion`

之前一直用 `/samantha/chat/completion`，那是个**侧接口**：能回答，但永远回
`conversation_id=0`、永远没有思维链。客户端真正的主引擎在 `biz.pak` 条目
`e02730_2735.js`（保留 `../../im-sdk/protocol/src/transform/uplink.ts` 等原始路径）。

现在 `client.py` 已切到正确端点，`im_protocol.py` 是新的协议层（57 个测试）。

| 能力 | 状态 |
| --- | --- |
| 对话（真端点、真 SSE） | ✅ 实测 |
| 真 `conversation_id` | ✅ 实测（`38458452011311362` 等） |
| **多轮（历史重放）** | ✅ **实测通过**：`犬夜叉 → 那他的哥哥？` 答出「杀生丸」 |
| OpenAI 兼容层 | ✅ 实测（返回真 conversation_id） |
| 思维链 | ❌ 仍只有 `block_type:10000`，无思考块 |
| 登录 | 扫码 2046 被挡；**Cookie 导入可用**（cmd 转义 cURL 已支持） |

**必须记住的形状**（错一个字节就被静默丢弃，服务端仍回 200）：

```jsonc
messages[0].content_block = [{"block_type": 10000,
                              "content": {"text_block": {"text": "问题"}}}]
```

* `content_obj` / 字符串 / `message.content` 全部无效；
* 历史里助手轮的 `message_status` 必须是 **0**，用户轮是 **1**。

## 当前阻塞：`710022004` 人机验证（不是限流）

```
12 月 5 日 22:20  连续探测 → 710022002（限流）
12 月 6 日 00:12  等待 1h46m 后仍被拒 → 410222004 变体：**710022004**
```

**`710022004` 与限流不同**：账号被人机验证标记，等待和重建 SDK 都无效。
必须用普通浏览器登录同一账号、发一条消息、通过它给的验证码，然后重新导出 Cookie。

`doctor` 的 hint 已按码区分（`710022002` → 查限流/SDK，`710022004` → 要人验证）。

### 解除后第一件事

```powershell
python -m doubao_client doctor --live          # 只需一次，确认通了
```

然后**只跑这两条，各一次，中间隔几分钟**：

```powershell
python tools\verify_multiturn_openai.py   # OpenAI 层的多轮（协议层已验证过）
python tools\verify_im.py --think         # 思维链还有没有希望
```

## 已完成的支线（离线，不碰上游）

* `reference/PROTOCOL.md`（自动化面见 git 历史） —— 客户端自带 Python 源码里的**50 个浏览器操作**、
  Windows/macOS 桌面操作、GAC 二进制命令协议。这是"客户端比网页强"的实证，
  但复刻需要客户端宿主进程，与无头定位冲突，故只记录不实现。
* `doubao_client/transcripts.py` —— 会话历史**落盘持久化**（容器重启不丢），
  带原子写、损坏容错、轮数/会话数上限。`/health` 会报告统计。

## 签名 SDK：不内置进仓库，但一条命令可从官方包重建

* **不内置**的原因：那是字节的混淆代码（公开仓库分发有授权风险），而且它**随版本轮换**，
  钉死的副本会在某次更新后静默失效。
* **官方更新接口**：探过了，**没有**客户端版本 API——
  `/download` 是 SPA、`/latest.json` 与 `/manifest.json` 均 404、
  `update.exe`（只有证书 URL）和 `Doubao.dll`（`check_update` 命中全是 Chromium 扩展那套）里
  都没有客户端自更新地址。只有按版本号拼的 CDN 路径，且仍在线（HEAD 200）。
* **可重建**：`python tools/fetch_sdk.py --version <ver>` 走
  `installer → PE .rsrc → zstd → tar → biz.pak → SDK`，带 sha256 校验。
  已用 815 MB 官方安装包端到端验证，产出 `5aaa1816…adc8c`（条目 5943 / 161,437 B），
  与独立解包结果逐字节一致。
* **轮换检测**：`python tools/fetch_sdk.py --check` 重跑签名自检；签名失败即说明 SDK 换代，
  bump 版本重取即可，其余代码不用动。

## 部署前提（重要，之前搞错过）

这套东西跑在**远程 Docker** 里：没有桌面、没有浏览器、没有 GUI。
所以任何"在本地开个浏览器窗口"的方案都不成立——那个 `browser_login.py` 已删除，
它是仓库里唯一还需要 Chromium 内核的模块。

**运行依赖只有：Python + `requests`、Node + `jsdom`（18.8 MB，纯 JS 的 DOM）。**
没有 Chromium / Playwright / Puppeteer，镜像见 `Dockerfile`（node:22-slim + python3）。

正确形态：**服务器拿挑战 → 滑块渲染在用户自己的浏览器里 → ticket 回传服务器 → 会话落在服务器上**。

## 登录：当前实现（手机号 + 短信，滑块交给人类）

```
服务器 (Docker, 无头)                     用户的浏览器
-------------------------                 --------------
POST /passport/open/send_code  → 1105
  ← 拿到 verify_center_decision_conf
GET /login  ────────────────────────────►  加载 secsdk captcha.js
                                           渲染滑块
POST /login/verify  ◄────────────────────  人划完 → ticket
POST send_code + verify_ticket  → 短信发出
POST /login/code    ◄────────────────────  人填 6 位验证码
validate_code → Set-Cookie sessionid
存 .doubao_session.json
```

已验证：`/login/start` 真能拿到滑块挑战（977 字节 conf，`subtype=slide`，
`verify_event=tt_send_code_others_type`），页面正常引用
`lf-cdn-tos.bytescm.com/.../secsdk-captcha/cn2/2.21.2/captcha.js`。
SDK 公开接口：`initVerifyCenter / renderCaptcha / getCaptchaWebId / SMS`。

**待验证**：滑块通过后 `successCb` 回传的 ticket 字段名，以及
`/passport/mobile/validate_code/` 在带 `mobile+code` 时是否放行（之前空参返回 16）。
页面上有诊断面板，会把这些原样打印出来。

## 其他登录路径（都已排除）

| 路径 | 结论 |
| --- | --- |
| 二维码扫码 | 能扫、能拿到 `scanned`，但确认被 `2046 为保证账号安全` 挡（两次实测，换指纹无效）→ 账号级限制 |
| `/passport/mobile/send_code/v1/` 等 | `16 该应用无权限` |
| 桌面浏览器窗口 | 只适合本机调试；Docker 里没有浏览器 |
| Cookie 导入 | 兜底可用，四种格式（含 `Copy as cURL`） |


## 一句话

用豆包 PC 客户端 2.37.18 自带材料重写的 OpenAI 兼容 API 已**对真上游跑通**（免浏览器、免登录），
现在卡在上游的**突发风控**上，需要等冷却后继续验证思考档 / 多轮 / 多模态。

## 已验证（都是真跑出来的，不是推断）

| 结论 | 证据 |
| --- | --- |
| 客户端没有私有网关，仍打 `www.doubao.com/samantha/chat/completion` | `Doubao.dll` 字符串 + `biz.pak` 条目 `e07207` |
| `biz.pak` 可解：12 字节头 + `(u16 id,u32 offset)` 表，10,030 条 | `tools/extract_assets.py --list` |
| 客户端自带 `webmssdk`（`window.byted_acrawler`），在 jsdom 里能出 `X-Bogus` | `signer/selftest.js` → `OK: X-Bogus = …` |
| X-Bogus 单次 4ms；12 并发各自不同、全部成功 | signer 子代理实测 |
| **签名 + `ttwid`（`GET /chat/` 下发）→ 匿名可对话**，出真实中文回答 | 非流式 9.5s；流式 24 chunk / 5.7s（`tools/e2e_check.py`） |
| 无签名 → `710022002`；有签名无 `ttwid` → `710012000 Invalid User ID` | `tools/verify_live.py` |
| 二维码登录：`create()` 返回 512×512 真 PNG，`poll()` 返回 `pending`，60s 过期 | `reference/PROTOCOL.md` |
| OpenAI 层：`/v1/chat/completions`（流式/非流式）、`/v1/models`、`/health` 全部工作 | 18 个离线用例 + 真上游 e2e |

关键反直觉发现：**`sessionid` 不是"能不能用"的门槛，`ttwid` 才是匿名身份**；`sessionid` 只决定"用谁的账号"。

## 当前阻塞 / 已解阻塞

突发风控 `710022002` 已实测完整时间线：

```
00:10  3 次调用成功（快档非流式 9.5s + 流式 5.7s）
00:11  连发第 4/5/6 次 → 710022002
00:12  等 75s 重试 → 仍拦
00:13  换全新 device_id + ttwid → 仍拦   ← 所以是按 IP
00:16  等 6 分钟 → 仍拦
00:57  等 47 分钟 → 仍拦
01:13  等 63 分钟 → ✅ 恢复
```

**结论：突发闸门按 IP 计，冷却 ≈ 63 分钟**（上界未知）。改参数、换身份都无效。
客户端内置 `DOUBAO_MIN_INTERVAL`（默认 1.0s）节流；建议实际使用 ≥ 3s/次。

## 冷却后的续跑结果（01:14）

| 检查 | 结果 |
| --- | --- |
| 快速档 | ✅ 309 字符中文回答，传输/签名/身份全对 |
| 思考档 | ⚠️ 无 `10040` 块（`think_chars=0`），只有正文与推荐问题 |
| 多轮 | ⚠️ ACK 只回 `conversation_id=0`，无法续接 |

→ 二者参数都按客户端发对了，差别在**身份**：匿名（只有 `ttwid`）只能快速档、无会话记忆。
**要解锁必须给 `sessionid`**（`python -m doubao_client login` 扫码，或 `--cookies` 导入）。
明细见 `reference/STATE.md`，一条命令可复跑：`python tools\resume_check.py --write`。

## 当前卡点：登录（2026-12-04 13:20）

| 路径 | 状态 |
| --- | --- |
| 二维码扫码 | 两次实测均 `scanned by phone` → **`2046 为保证账号安全，暂不支持此操作`**；换 Chrome UA + `sec-ch-ua` + 持久化 `s_v_web_id` 后结果不变 → **账号/服务端层面的登录限制**，不再尝试 |
| 短信验证码 | `/passport/open/send_code` 要**滑块（1105）**；`/passport/mobile/send_code/v1/`、`/passport/web/login/` 等一律 `16 该应用无权限` → 不可 headless |
| Cookie 导入 | ✅ **唯一确定可用**；支持 JSON dict / JSON list / Netscape / `Copy as cURL` 四种格式 |

```powershell
# 最省事：F12 → Network → 任意 doubao.com 请求 → 右键 Copy as cURL(bash) → 存成 curl.txt
python -m doubao_client login --cookie-file curl.txt
python tools\resume_check.py --write
```

## 接下来的待办（按顺序）

1. **拿到登录态**（二选一）
   ```powershell
   $env:DOUBAO_LOGIN_UA='chrome'; python tools\qr_watch.py   # 再试一次二维码
   python -m doubao_client login --cookie-file cookies.json  # 或：浏览器导出后导入（最稳）
   python tools\resume_check.py --write                      # 验证三项
   ```
   期望：思考档出现 `2001/10040`；多轮拿到真实 `conversation_id` 并能回忆上文。

2. **图片 / 文件上传**（纯代码，不依赖登录即可写）
   流程见 `reference/PROTOCOL.md` §3：
   `/alice/resource/prepare_upload` → `/top/v1?Action=ApplyImageUpload`（AWS SigV4）
   → TOS `POST /upload/v1/{store_uri}`（`Content-CRC32`）→ `CommitImageUpload`。
   `protocol.py` 里 `image_block()` / `file_block()` / `attachment_block()` 已就绪。

3. **生成类**（图片 2010 / 视频 2021 / 音乐 2005）
   同一端点换 `content_type`；视频还要接 `/samantha/chat/async/stream`。

4. **桌面端专有能力**（最有想象空间，纯调研）
   `pip_main.exe`（豆包操作电脑）、`sdks/aha_cua`、`task-mode-resource`（browser_use / computer_use）、
   `mcp_helper.dll`。先在 `python tools\extract_assets.py` 解出的 `build/bizpak` 里搜
   `aha_cua` / `computer_use` / `task_mode`，定位它们的接口面。

## 已知坑（都踩过，别再踩）

| 坑 | 处理 |
| --- | --- |
| 上游 SSE 无 charset，requests 按 latin-1 解码 → 中文乱码 | `client._iter_lines_utf8()` 强制 UTF-8 |
| `ttwid.bytedance.com` 发的 ttwid **不认** | `bootstrap()` 优先 `GET www.doubao.com/chat/` |
| ttwid 参与签名 md5 原像，必须原样（`1%7C…`）传 | `Signer.sign(ttwid=...)` 不解码 |
| 签名不能缓存（内嵌时间戳） | 每请求一次 `/sign` |
| 签名侧车冷启 2–4s，别按请求启动 | `Signer` 单例 + `SignerUnavailable` 兜底 |
| PowerShell 无 heredoc；`*>` 写的是 UTF-16 | 脚本落文件 + `Out-File -Encoding utf8` |
| `pb.desc` / `pb_server.desc` 是飞书 IM 的 proto | 对话接口无关，别再往里挖 |

## 环境与仓库

| 项 | 值 |
| --- | --- |
| 工作区 | `F:\Doubao_sandbox`（客户端解包在 `app/`，815MB 安装包在 `download/`） |
| 项目 | `F:\Doubao_sandbox\doubao2api-client` |
| 远端 | `git@github.com:re-proxy/doubao2api.git`（默认分支 `main`，空库） |
| Git 身份 | GitHub `Costiae`（SSH 已验证；提交邮箱用 noreply，不写入文档） |
| 依赖 | Python `requests`；Node + `jsdom`（`npm install --prefix signer`） |
| 会话 | `.doubao_session.json`（含 device_id / ttwid / 登录后另有 sessionid，**已 gitignore**） |
| 隐私 | `reference/STATE.md`：数据地图、出网三处、自查命令；`python -m doubao_client harden` 收紧 ACL |
| 客户端包指纹 | `7EDA546F43AF056055A9AB74039106ED3D42A2D3C8540159A50D4BA720F37D32` |

## 仓库里没有的东西（有意为之）

* `signer/vendor/webmssdk.js` —— 字节的混淆签名 SDK，**不公开分发**；
  用 `python tools\extract_assets.py` 从**你自己的**客户端副本里现场还原（sha256 `5aaa1816…adc8c`，条目 5300/id 5943）。
* `build/`（解包出来的 513MB JS）、`node_modules/`、会话文件 —— 见 `.gitignore`。
* `recon/` 原始目录里的实验脚本已抽成 `tools/recon/`，可独立复核打包格式与字符串检索。
