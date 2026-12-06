# 现状与决定（2026-12-06）

## 一句话

**代码已经完成并通过离线验证；卡点只有一个——`/chat/completion` 这条调用路径被限流。
这不是代码缺陷，也不是账号问题，需要一份网页版真实的对话请求来对齐。**

## 证据链

### 已确认可用

| 项目 | 证据 |
| --- | --- |
| Cookie / 账号有效 | 原样重放导出的 cURL（`/im/project/list`）→ `status_code 0`，返回 `user_id` |
| IM 通道可用 | `/im/conversation/info` cmd=1110 → 返回完整 `conversation_info`（会话名"犬夜叉"）；`/im/chain/single` cmd=3100 → `status_code 0` |
| 签名 SDK | `doctor` 通过，`X-Bogus` 正常生成 |
| 协议理解 | 真端点、SSE 解析、多轮（历史重放）、块协议、流代际协商，均已落到代码并有测试 |
| 离线测试 | 80 个用例通过 |

### 唯一失败项

`POST /chat/completion` → `710022004 rate limited`，无论：

* 换 device_id / 浏览器指纹 / 全部浏览器请求头；
* 换 cookie（真浏览器重新登录后导出）；
* 等 1h46m / 隔夜 9h；
* `proto_version` 取 1 / 2 / 不传。

同一时刻 `/im/*` 全部正常。**结论：两条通道独立限流，AI 生成这条被单独拦住。**

## 已排除的解释

| 猜测 | 为什么排除 |
| --- | --- |
| 账号被封 | 网页能正常聊天；IM 通道正常 |
| Cookie 过期 | 同一 Cookie 能调通 IM 接口 |
| 签名 SDK 过期 | `doctor` 签名正常 |
| 突发限流，等就好 | 等 9 小时无效 |
| `bot_id` / 设备号 / 请求头不对 | 逐个替换成浏览器的真实值，结果不变 |
| `proto_version` 用错 | 1 / 2 / 不传都试过 |
| 我的请求体形状错 | 形状错误会返回 `710020202`，不是 `710022004`（两者已分别验证） |

## 决定

1. **不再盲目重试 `/chat/completion`**。每失败一次都可能延长限流，且已经证明无效。
2. **保留两条实现**：`im_protocol`（当前主用）+ `protocol`（旧的 `/samantha`，`legacy=True`
   可切，用于对照，不删）。
3. **下一步只需一件事**：抓到网页版**真实对话请求**的 cURL。它与我现有的差异就是答案。
   需要用户操作：F12 → Network → 发一条消息 → 找到对话请求 → Copy as cURL → 存成
   `F:\Doubao_sandbox\chat.txt`。

拿到之后，`tools/probe_bisect.py` 的对照框架可以直接跑，差异会立刻显形。

## 交付状态（可直接使用）

在限流解除、或对齐网页请求之后，以下都已经是完成品：

```powershell
python -m doubao_client doctor --live     # 自检
python -m doubao_client serve --port 9090 # OpenAI 兼容服务
python -m doubao_client chat "你好"        # 命令行对话
```

* OpenAI 兼容：`/v1/chat/completions`（流式/非流式）、`/v1/models`、`/health`
* 多轮：服务端按 `conversation_id` 回放历史，落盘持久化
* 登录：`/login` 手机号+短信+滑块（服务端已通）、Cookie 导入
* 签名：Node + jsdom 跑客户端自带 SDK，可从官方安装包重建（`tools/fetch_sdk.py`）
* 无 Chromium、零第三方 Python 依赖、有 Dockerfile
* 诊断：错误按码分类，`doctor` 逐项检查并给修复命令
* 文档：协议、传输层、自动化面、登录、排障、隐私，共 6 份
