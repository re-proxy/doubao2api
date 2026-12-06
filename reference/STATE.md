# 现状与证据（2026-12-06）

> `docs/` 目录在文件系统层面损坏（WinError 1392，读不了也删不掉），
> 内容已迁到 `reference/`。原 `docs/` 从未进入 git，所以只能按已确认的事实重写。

## 已完成且通过离线验证

| 项 | 状态 | 依据 |
| --- | --- | --- |
| 协议理解 | ✅ | 真端点、SSE、块协议、流代际、请求体形状、多轮历史重放，全部落到代码 |
| 签名 SDK | ✅ | Node + jsdom 跑客户端自带 `webmssdk`；可从官方安装包重建（`tools/fetch_sdk.py`，已用 815 MB 安装包验证，sha256 一致） |
| 无 Chromium | ✅ | 只剩 Node + jsdom（纯 JS DOM） |
| OpenAI 兼容层 | ✅ | `/v1/chat/completions`（流式/非流式）、`/v1/models`、`/health` |
| 多轮 | ✅ | 历史重放实测通过（`犬夜叉 → 哥哥` 答出杀生丸）；落盘持久化 |
| 登录：Cookie 导入 | ✅ | 支持 JSON dict / JSON list / Netscape / `Copy as cURL`（含 cmd 转义） |
| 登录：手机+短信 | ⚠️ | 路由已定位到 `/passport/aff/web/mobile/send_code/`，卡在缺一个 body 字段 |
| 错误诊断 | ✅ | 按码分类（`710022002` 限流 / `710022004` 重限流 / `710020202` 形状错 / `16` 应用无权限 / `4` 参数错误），`doctor` 逐项检查并给修复命令 |
| 离线测试 | ✅ | 89 个用例 |
| Docker | ✅ | `Dockerfile`（node:22-slim + python3，npm ci 只装 jsdom） |

## 当前阻塞

### 1. AI 生成被限流（外部原因，代码无法解决）

`POST /chat/completion` 恒返 `710022004`。已排除：

| 假设 | 排除方式 |
| --- | --- |
| 账号被封 | 网页能正常聊天；`/im/*` 接口全部正常 |
| Cookie 过期 | 同一 Cookie 能调通 IM（`status_code 0` + `user_id`） |
| 签名 SDK 过期 | `doctor` 通过，`X-Bogus` 正常生成 |
| 等一等就好 | 等 1h46m、隔夜 9h 均无效 |
| bot_id / 设备号 / 请求头 | 逐个换成浏览器真实值，结果不变 |
| proto_version | 1 / 2 / 不传都试过 |
| 请求体形状 | 形状错会返回 `710020202`，与 `710022004` 是两个码 |

**结论**：AI 生成这条调用路径被单独限流，IM 通道不受影响。

### 2. 短信登录缺一个字段

`/passport/aff/web/mobile/send_code/` 返回 `4 参数错误`（不是「无权限」），
说明路由和应用身份都对，只差 body 字段。试过 8 种形状都还是 `4`。

**需要一件事**：在**桌面客户端**里点一次「手机号登录 → 获取验证码」，
抓这个请求的 body。网页版抓不到（走另一套）。

## 怎么继续

```powershell
python -m doubao_client doctor --live     # 自检（一次就够，别连发）
python -m doubao_client serve --port 9090 # OpenAI 兼容服务
python -m doubao_client login --sms 138…  # 短信登录（当前会报 4 参数错误）
```

要验证思维链，等限流解除后跑 `python tools\probe_v2.py`（一次确认三点：
服务端是否接受 `proto_version:2`、块事件外层键、思考块类型）。

## 工具索引

| 工具 | 用途 |
| --- | --- |
| `tools/fetch_sdk.py` | 从官方安装包重建签名 SDK（`--check` 查轮换） |
| `tools/probe_im_paths.py` | 从 bundle 抽全部 `/im/*` 路径与 uplink_key |
| `tools/probe_passport_table.py` | 导出 passport 端点表（71 条） |
| `tools/probe_im_read.py` | 用 IM 通道读真实会话 |
| `tools/probe_v2.py` | 请求块协议（proto_version=2） |
| `tools/survey_automation.py` | 客户端「操作电脑/浏览器」能力清单 |
| `tools/check_secrets.py` | 提交前凭据扫描（已装 pre-commit） |
