# doubao2api-client

用**官方豆包 PC 客户端（2.37.18）的材料**重写的豆包 API，对外是 OpenAI 兼容接口。

和原版 [doubao2api](https://github.com/wangchuxiaoji-oss/doubao2api) 的根本区别：
**不需要浏览器**。没有 Chromium、没有 Playwright、没有 noVNC，也不需要常驻一个"已登录的浏览器"。

* 签名：客户端里自带字节的 `webmssdk`（`window.byted_acrawler`），我们原样放进 jsdom 里跑，拿到 `X-Bogus`；
* 指纹：请求参数按客户端 `getCommonParams` 构造（`client_platform=pc_client`、`runtime=local_web`、`chromium_version=147.0.7727.149` …）；
* 传输：纯 HTTP + SSE，一个 `requests.Session` 就够；
* 服务层：Python 标准库 `ThreadingHTTPServer`，零第三方依赖（只需要 `requests`）。

```
┌──────────── 你的 Agent / OpenAI SDK ─────────────┐
│  POST /v1/chat/completions  (stream / non-stream) │
└───────────────────────┬──────────────────────────┘
                        │
              ┌─────────▼──────────┐
              │ doubao_client/     │  OpenAI ↔ 豆包协议翻译
              │  server.py         │  参数/请求体/SSE 解码
              │  client.py         │
              │  protocol.py       │
              └─────────┬──────────┘
           ┌────────────┴─────────────┐
           │                          │
   ┌───────▼────────┐        ┌────────▼─────────┐
   │ signer/ (Node) │        │ www.doubao.com   │
   │ jsdom + 客户端  │        │ /samantha/...    │
   │ 自带 webmssdk   │        │ SSE              │
   └────────────────┘        └──────────────────┘
```

## 现在能跑什么

| 能力 | 状态 |
| --- | --- |
| 对话（快速 / 思考 / 专家三档） | ✅ 已实现；**快速档已对真上游跑通**（非流式 9.5s / 流式 24 chunk·5.7s） |
| 流式 SSE 输出（OpenAI chunk 格式） | ✅ 已对真上游跑通 |
| OpenAI 兼容 `/v1/chat/completions`、`/v1/models`、`/health`、`/auth/status` | ✅ |
| 客户端自带签名 SDK 在 Node 里出 `X-Bogus` | ✅ 实测（`signer/selftest.js`） |
| 免浏览器二维码登录 / Cookie 导入 | ✅ 二维码实测可取可轮询（`reference/PROTOCOL.md`） |
| **匿名态直接对话**（不登录） | ✅ 实测可行：`ttwid` 即匿名身份，签名通过就有回答 |
| 思维链（`reasoning_content`） | ⚠️ 请求侧已按客户端发 `use_deep_think`；**匿名态实测无 `10040` 块**（`think_chars=0`），需登录后复测 |
| 多轮（`conversation_id` 续接） | ⚠️ 协议已实现；**匿名态实测上游只回 `conversation_id=0`**，续接需登录 |
| 图片 / 文件输入、图片·视频·音乐生成 | ✅ 生图和视频生成已实现：`POST /v1/images/generations`、`POST /v1/videos/generations`（见下节）；图片/文件**输入**与音乐生成仍是路线图 |
| 桌面端 agent 能力（`pip_main`、`aha_cua`、`task-mode`） | 🔍 仅记录，未接 |

### 限流与风控（实测）

上游对**突发**请求会直接回 `710022002`（风控拦截），即使签名完全正确：

* 连续发十几个请求后必现；静置 75 秒、6 分钟、47 分钟仍拦截，**63 分钟后恢复**，换 `device_id`+`ttwid` 也不恢复 → 判为**按 IP 的冷却约一小时**；
* 客户端因此内置节流：`DOUBAO_MIN_INTERVAL`（默认 1.0s）保证两次上游调用之间的最小间隔；
* 完全不带签名时同样是 `710022002`；带签名但缺 `ttwid` 则是 `710012000 Invalid User ID`。

> 开发期实测时间线：00:10 三次调用成功（非流式 9.5s、流式 24 chunk·5.7s）→ 00:11 连发即被锁 →
> 00:12/00:16/00:57 三轮重试全拦 → **01:13 恢复**。它就是"突发次数"的闸门，不是签名问题；
> 改参数、换身份都无效，只有降速和等待。

所以真实使用请控制频率；服务端会把风控返回 503，并在 `error.code` 里带上游码，便于上层退避。

## 运行依赖（没有 Chromium）

| 需要 | 用途 | 体积 |
| --- | --- | --- |
| Python 3.10+ | 服务层（标准库）+ HTTP 客户端（`requests`） | 镜像内 ~50 MB |
| Node ≥18 | 跑签名侧车 | 镜像内 ~60 MB |
| `jsdom` | 纯 JS 的 DOM 实现，让客户端自带的 `webmssdk` 能在 Node 里跑 | 18.8 MB |

**不需要**：Chromium、Playwright、Puppeteer、Selenium、Xvfb、noVNC、任何浏览器内核下载。
`jsdom` 和 Playwright 的区别就在这儿——前者是 JS 写的 DOM 模拟器，后者要下一整个浏览器。

```bash
docker build -t doubao2api-client .
# 签名 SDK 不随仓库分发（字节的混淆代码，且随版本轮换），
# 构建时从官方安装包现场解出来再挂进去：
python tools/fetch_sdk.py --version 2.37.18     # 下载 + 解包 + 校验，约 5 分钟
docker run -d -p 9090:9090 \
  -v "$PWD/signer/vendor:/app/signer/vendor:ro" \
  -v "$PWD/data:/data" \
  -e DOUBAO_API_KEY=your-key \
  doubao2api-client
```

### 签名 SDK 的获取与轮换

SDK 是**版本化资产**，钉死会静默失效，所以做成可重新生成：

| 命令 | 作用 |
| --- | --- |
| `python tools/fetch_sdk.py --version 2.37.18` | 从官方 CDN 下安装包 → PE 资源 → zstd → tar → `biz.pak` → SDK，校验 sha256 |
| `python tools/fetch_sdk.py --local <installer.exe>` | 用你手上已有的安装包（离线/更快） |
| `python tools/fetch_sdk.py --check` | 重跑签名自检：SDK 还能出 `X-Bogus` 吗 |
| `python tools/fetch_sdk.py --list` | 只列出候选条目，不写文件 |

**没有**公开的"最新版本"接口（实测：`/download` 是 SPA，`/latest.json`、`/manifest.json` 均 404，
`update.exe` / `Doubao.dll` 里也没有客户端自更新 URL）。版本号只能从官方下载页或已装客户端拿。
所以轮换靠**检测**而不是靠猜：定期跑 `--check`，一旦签名失败就 bump 版本重取。

实测（2.37.18 官方安装包，815 MB）：`.rsrc` @0x3ff000 → zstd 帧 @0xa3f098 →
`local_webcontents/biz/biz.pak`（187.7 MB）→ 10,030 条 → SDK 条目 5943 / 161,437 B /
sha256 `5aaa1816…adc8c`，与仓库外独立解包结果一致。

容器里登录：浏览器打开 `http://<host>:9090/login?key=your-key`（`?key=` 只在设置了
`DOUBAO_API_KEY` 时生效，用于跨主机访问登录页；本机回环访问不需要）。

## 快速开始

> 先看 `STATUS.md`：当前进度、卡在哪、冷却后按什么顺序继续验证。

```powershell
# 0) 依赖（只有一个）
pip install -r requirements.txt
npm install --prefix signer            # jsdom，仅签名侧车需要

# 1) 从**你自己的**客户端副本里解出资源 + 签名 SDK（仓库不含该 SDK）
python tools\extract_assets.py --list

# 2) 验证签名侧车（不联网、不登录，应打印出 X-Bogus）
python -m doubao_client sign --ttwid "1%7Ctest"

# 3) 登录（可选：匿名态就能用快速档；登录后才解锁思维链/多轮/历史）
python tools\qr_watch.py                            # 自动刷新二维码 + 扫码后自动保存（推荐）
python -m doubao_client login                       # 同上，但只出一张（60s 内有效）
python -m doubao_client serve                       # 或起服务后浏览器打开 /login 扫码
python -m doubao_client login --cookies "sessionid=xxx; ttwid=yyy; passport_csrf_token=zzz"
python -m doubao_client login --cookie-file cookies.txt --netscape

# 4) 自检：应判为 NOT LOGGED IN（说明传输+签名都被接受），而不是 RISK CONTROL
python tools\verify_live.py

# 5) 真实端到端：进程内起服务，直接打上游
python tools\e2e_check.py --model doubao --stream

# 6) 起服务
python -m doubao_client serve --port 9090
```

```bash
curl http://127.0.0.1:9090/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{"model":"doubao-think","stream":true,
       "messages":[{"role":"user","content":"用三句话解释量子纠缠"}]}'
```

```python
from openai import OpenAI
client = OpenAI(base_url="http://127.0.0.1:9090/v1", api_key="unused")

for chunk in client.chat.completions.create(
        model="doubao-expert",
        messages=[{"role": "user", "content": "证明勾股定理"}],
        stream=True):
    d = chunk.choices[0].delta
    if getattr(d, "reasoning_content", None):
        print(d.reasoning_content, end="")   # 思维链
    if d.content:
        print(d.content, end="")
```

## 模型与模式

| 模型 ID | `need_deep_think` | 说明 |
| --- | --- | --- |
| `doubao` / `doubao-pro` | 0 | 快速 |
| `doubao-think` | 1 | 思考，返回 `reasoning_content` |
| `doubao-expert` | 3 | 专家（`use_auto_cot`） |

请求体额外支持 `conversation_id`（续接多轮）与 `bot_id`（覆盖默认 Bot）。

| `GET /v1/models` | 模型列表（含 Seedream / Seedance 媒体模型） |
| `GET /health` | 进程健康（不含网络探测） |
| `GET /auth/status` | 会话探活（会真发一次对话） |
| `GET /login` | 浏览器扫码登录页（仅回环地址免 Key） |
| `GET /login/qr` · `GET /login/status` | 二维码 PNG / 轮询状态（供脚本调用） |
| `POST /v1/chat/completions` | 对话，`stream` 可选 |
| `POST /v1/images/generations` | 生图（OpenAI images 格式），返回 `data: [{url}]` |
| `POST /v1/videos/generations` | 视频生成（异步任务，阻塞等待成片 URL） |

### 生图

```bash
curl http://127.0.0.1:9090/v1/images/generations \
  -H "Content-Type: application/json" -d '{
    "model": "Seedream 4.5",
    "prompt": "一只橘猫，水彩风格",
    "ratio": "16:9"
  }'
```

返回 `{"created":..., "data":[{"url":"..."}], "images":[...]}`。
字段兼容：`ratio` / `aspect_ratio` / OpenAI 的 `size`（如 `1024x1024` → `1:1`）、
`style`、`n`（1-4，逐次调用）、`response_format`（`url` 或 `b64_json`）。
模型：`Seedream 5.0` / `Seedream 5.0 Lite` / `Seedream 4.5` / `Seedream 4.0`。

### 视频

```bash
curl -m 600 http://127.0.0.1:9090/v1/videos/generations \
  -H "Content-Type: application/json" -d '{
    "model": "Seedance 2.0 Mini",
    "prompt": "一只柴犬在沙滩上奔跑",
    "duration": 5,
    "ratio": "16:9"
  }'
```

上游是异步的：提交后约 1-5 分钟成片。本接口**阻塞等待**视频 URL
（轮询会话消息直到出现 `creation` 里的视频），超时返回 504。
返回 `{"status":"completed","data":[{"url","cover_url"}],"videos":[{"video_url","cover_url"}],"archived":true}`。
模型：`Seedance 2.5` / `Seedance 2.0` / `Seedance 2.0 Mini`；`duration` 4-15 秒（默认 10）。

> 上游把视频当会话里的 AI 创作执行，每提交一次会新建一个会话。生完拿到 URL 后会自动
> 调 `/alice/conversation/archive` 把它归档（`archived:true`），侧栏不会留下记录。
> `generate_video(..., archive=False)` 可关闭。

> 视频/生图消耗每日免费额度；额度用尽时上游会在消息里给出相应提示，接口按上游错误返回。


登录接口默认**只允许本机访问**（`127.0.0.1`/`::1`）；即使设了 `DOUBAO_API_KEY`，本机浏览器也能直接打开 `/login` 扫码。

## 配置

| 环境变量 | 默认 | 说明 |
| --- | --- | --- |
| `DOUBAO_API_KEY` | 空 | 空=不鉴权；`any`=接受任意非空 Bearer；否则精确匹配 |
| `DOUBAO_HOST` / `DOUBAO_PORT` | `127.0.0.1` / `9090` | 监听地址 |
| `DOUBAO_SESSION_FILE` | `.doubao_session.json` | 会话与设备身份 |
| `DOUBAO_SIGN_MODE` | `client` | `client` 走签名侧车；`none` 仅调试 |
| `DOUBAO_SIGNER_PORT` | 自动 | 复用已有侧车端口 |
| `DOUBAO_USER_AGENT` | 客户端 UA | 覆盖 UA |

## 目录

```
doubao_client/
  protocol.py     请求体构造 + SSE 事件解码（协议知识都在这里）
  params.py       客户端指纹常量（每条都标注了 biz.pak 出处）
  client.py       HTTP/SSE 客户端：chat / chat_stream / health / ttwid 自举
  signer.py       Node 签名侧车的 Python 端
  session.py      设备身份 + Cookie jar
  server.py       OpenAI 兼容服务（stdlib）
  auth.py         二维码登录 / Cookie 导入
  __main__.py     CLI：login / status / chat / serve / sign
signer/           Node 侧车：jsdom + 客户端自带 webmssdk（vendor 不随仓库分发）
tools/            extract_assets.py（解包）、verify_live.py（传输层探针）、
                  e2e_check.py（真上游端到端）、mode_census.py（三档取证）、qr_login.py
tools/recon/      解包期的取证脚本：strings/scan/ctx/find/paths/parse_pak/pb_dump
reference/        PROTOCOL.md（协议与传输层实测）、STATE.md（现状与证据）
tests/            18 个离线用例（协议、请求体、OpenAI 层）
STATUS.md         当前状态与接力清单
```

## 为什么这么做（对比旧方案）

| | doubao2api（旧） | 本项目 |
| --- | --- | --- |
| 运行依赖 | Chromium + Playwright + 持久化用户目录 | 一个 `requests` + 一个 `node` 进程 |
| 签名来源 | 页面内 `fetch` 钩子自动注入 `a_bogus` | 客户端自带 `webmssdk` → `frontierSign` |
| 登录 | 扫码后把 Cookie 注入浏览器目录 | 扫码直接落 Cookie 文件 |
| 部署 | 需要 `playwright install chromium`、内存数百 MB | `pip install requests` 即可 |
| 脆弱点 | 页面一改版就崩；浏览器常驻 | SDK 与协议都来自同版本客户端，可重解包复核 |

代价：客户端只把 `X-Bogus` 暴露成 API，`a_bogus` 需要网页侧胶水，目前不生成（详见 `reference/PROTOCOL.md`）。

## 出故障了

先跑 `python -m doubao_client doctor`（加 `--live` 会真发一次请求）。

错误分两类，处理方式相反：

| 错误码 | 含义 | 该怎么办 |
| --- | --- | --- |
| `710022002` | 突发限流 | 等（实测约 63 分钟），调大 `DOUBAO_MIN_INTERVAL` |
| `710022004` | 更重的限流（上游文案就是 `rate limited`） | 等更久；浏览器养一下账号 |
| `710020202` | 请求体形状错 | 看 `reference/PROTOCOL.md` §3 |
| `710020702` | 服务端内部错误 | 通常伴随形状问题 |
| `16` | 该应用无权限 | 路由不是桌面端那条 |
| `4` | 参数错误 | 路由对了，缺字段 |
| `710012000` | 身份失效 | `ttwid` 会自愈；否则重新登录 |

完整证据链见 **[reference/STATE.md](reference/STATE.md)**。

```bash
python tools/fetch_sdk.py --check      # 签名自检：SDK 还能用吗
python tools/fetch_sdk.py --version <新版本> --force   # 重建
```

## 隐私与数据

登录态**只落在本地**，且默认只有你自己能读：`.doubao_session.json`（Cookie + 设备身份）以 `0600` 写入，
Windows 上再用 `icacls` 去掉继承、只授权当前账户。仓库里不含任何真实凭据——`.gitignore` 覆盖了
会话文件、Cookie、二维码、`.env`、私钥等；日志只记 `方法 + 路径 + 状态码`，**丢弃查询串**；
登录页与登录接口**只允许回环地址**（跨主机需 `?key=`）。

出网只有三处：`www.doubao.com`（业务）、`ttwid.bytedance.com`（`ttwid` 兜底）、`127.0.0.1`（本地签名侧车）。
没有遥测，没有更新检查。完整数据地图与自查命令见 **reference/STATE.md**。

## 合规

* 本仓库只做**协议互操作**，不修改、不绕过客户端的鉴权与收费逻辑；使用的是你自己的账号登录态。
* 客户端材料只做**静态解包**，从未执行 `Doubao.exe` 或安装程序（见工作区根目录 `README.md` 的校验记录）。
* 自动化访问可能触发对方风控、也可能违反其用户协议——请自行评估，控制频率，不要用于商业分发。

## 许可

Apache-2.0（与原项目一致）。
