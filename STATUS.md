# 状态记录

> 快照时间：**2026-12-04 01:00 (+08)** ｜ 上一次真上游成功：**00:10** ｜ 当前状态：**IP 风控冷却中**
> 本文件用于跨会话接力：先读这里，再读 `README.md` 与 `docs/CLIENT_PROTOCOL.md`。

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
| 二维码登录：`create()` 返回 512×512 真 PNG，`poll()` 返回 `pending`，60s 过期 | `docs/LOGIN.md` |
| OpenAI 层：`/v1/chat/completions`（流式/非流式）、`/v1/models`、`/health` 全部工作 | 18 个离线用例 + 真上游 e2e |

关键反直觉发现：**`sessionid` 不是"能不能用"的门槛，`ttwid` 才是匿名身份**；`sessionid` 只决定"用谁的账号"。

## 当前阻塞

上游对突发请求回 `710022002`（不是签名问题）：

```
00:10  3 次调用成功（快档非流式 9.5s + 流式 5.7s）
00:11  连发第 4/5/6 次 → 710022002
00:12  等 75s 重试 → 仍 710022002
00:13  换全新 device_id + ttwid → 仍 710022002   ← 所以是按 IP
00:16  等 6 分钟重试 → 仍 710022002
00:57  等 47 分钟重试 → 仍 503（710022002）
```

**结论：突发闸门按 IP 计，冷却期 ≥ 47 分钟**（具体上限未知）。改参数、换身份都无效。
客户端因此内置 `DOUBAO_MIN_INTERVAL`（默认 1.0s）节流；建议实际使用 ≥ 3s/次。

## 冷却后待办（按顺序，每步都很省请求）

1. **冒烟复现**（1 次请求）
   ```powershell
   python tools\e2e_check.py --model doubao --prompt "用一句话说明什么是SSE"
   ```
   期望：`finish=stop` + 正常中文回答。若仍 710022002，继续等。

2. **思考档 / 思维链**（1 次请求）
   ```powershell
   python tools\mode_census.py "9.11和9.9哪个大？先思考再回答" "1"
   ```
   期望：`types` 里出现 `(2001, 10040)`，`think` 非空。
   - 若仍无 `10040` → 匿名不给思维链，需 `python -m doubao_client login` 后复测；
   - 顺手确认 `content_type=2008`（搜索/思考增量）是否也出现。

3. **多轮 `conversation_id`**（2 次请求，中间隔 5s）
   匿名态 ACK 回 `conversation_id=0`；登录后应变成真实会话 id。
   验证：第一轮记录 `conversation_id`，第二轮带上它问"我叫什么"，看是否续接。

4. **图片 / 文件上传**（未实现，纯代码工作量）
   流程已记录在 `docs/CLIENT_PROTOCOL.md` §3：
   `/alice/resource/prepare_upload` → `/top/v1?Action=ApplyImageUpload`（AWS SigV4）
   → TOS `POST /upload/v1/{store_uri}`（`Content-CRC32`）→ `CommitImageUpload`。
   接完在 `protocol.py` 已有 `image_block()` / `file_block()` / `attachment_block()` 可直接用。

5. **生成类**（图片 2010 / 视频 2021 / 音乐 2005）
   同一端点，换 `content_type` 与该 block 结构；视频要接 `/samantha/chat/async/stream`。

6. **桌面端专有能力**（最有想象空间，纯调研）
   `pip_main.exe`（豆包操作电脑）、`sdks/aha_cua`、`task-mode-resource`（browser_use / computer_use）、
   `mcp_helper.dll`。先找它们的接口面：在 `build/bizpak` 里搜 `aha_cua` / `computer_use` / `task_mode`。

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
| Git 身份 | `Costiae` (user.name=Constantine, 1462104748@qq.com)，SSH 已验证 |
| 依赖 | Python `requests`；Node + `jsdom`（`npm install --prefix signer`） |
| 会话 | `.doubao_session.json`（含 device_id / ttwid，**已 gitignore**） |
| 客户端包指纹 | `7EDA546F43AF056055A9AB74039106ED3D42A2D3C8540159A50D4BA720F37D32` |

## 仓库里没有的东西（有意为之）

* `signer/vendor/webmssdk.js` —— 字节的混淆签名 SDK，**不公开分发**；
  用 `python tools\extract_assets.py` 从**你自己的**客户端副本里现场还原（sha256 `5aaa1816…adc8c`，条目 5300/id 5943）。
* `build/`（解包出来的 513MB JS）、`node_modules/`、会话文件 —— 见 `.gitignore`。
* `recon/` 原始目录里的实验脚本已抽成 `tools/recon/`，可独立复核打包格式与字符串检索。
