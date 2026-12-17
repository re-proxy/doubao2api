# Docker 实测记录（WSL2 Ubuntu）

环境：WSL2 Ubuntu，Docker 29.9.1。

## 构建

```bash
docker build -t doubao2api:test .
```

成功。镜像 564 MB（node:22-slim + python3 + jsdom，无浏览器）。

## 运行

```bash
docker run -d --name doubao-test -p 19090:9090 -p 19091:19091 \
  -v ~/doubao-data:/data doubao2api:test
```

```json
GET /health
{"status":"ok","logged_in":false,"sign_mode":"client","device_id":"...","requests":0,...}
```

容器内 `doctor`：

```
[OK] session   cookies=0 sessionid=no
[OK] sdk       webmssdk.js (161437 bytes)
[OK] signing   X-Bogus ...
```

签名在容器里正常工作。

## 登录：pair 流程在容器内成立

容器里：

```bash
docker exec -d doubao-test sh -c \
  "python -m doubao_client login --pair --pair-host 0.0.0.0 --pair-port 19091 --timeout 240 > /tmp/pair.log 2>&1"
```

输出带 token 的 URL，并写出离线页面 `/app/doubao-login-xxxx.html`。

从容器外（宿主机）模拟浏览器：

| 步骤 | 结果 |
| --- | --- |
| `GET /login/browser?token=...` | HTTP 200，9768 字节，页面含 token |
| `POST /login/collect`（带真实网页 jar，16 个 cookie） | `{"ok":true,"cookies":16,"logged_in":true}` |
| 容器内 `/data/doubao_session.json` | 16 个 cookie，`user_token: True`，`sessionid: False` |
| 重启容器后 `/health` | `logged_in: true` |

注意：`logged_in` 是启动时读的 session 文件，pair 登录写入后需要重启 serve 才生效
（目前没有热加载）。

## 实测中修掉的问题

pair 流程原本强制要求 `sessionid`，但网页登录拿到的是 `user_token`（没有
`sessionid`），会被直接拒绝。已改为接受任一网页/桌面凭据：

- `pairing.py` 新增 `has_login_credential()`：`user_token` / `flow_cur_user_sec_id` /
  `sessionid` / `sessionid_ss` / `sid_tt`
- `login_browser_page.py` 前端校验同步放宽
- `browser_login.py` 的 `REQUIRED` 同步包含 `user_token`

## 更正：之前不是"上游限流"，是会话过期

上面那一版用的是 12-13 抓的 jar。12-17 复查时 `/passport/account/info/v2/` 对
它返回 `{"error_code":13,"description":"会话过期，请重新登录"}`。拿这个过期会话
调用 `/chat/completion`，上游会回 `710022002 当前服务访问频繁` —— 很容易误读成
限流。

用浏览器**重新登录**后拿到 36 个 cookie（`user_token` + `sessionid` 都在），同一份
代码、同一个容器，一次就通了：

```
=== health ===
{"status":"ok","logged_in":true,"sign_mode":"client","device_id":"...","uptime_s":1.6}

=== chat ===
{"object":"chat.completion","conversation_id":"38460943535417346",
 "choices":[{"message":{"role":"assistant","content":"收到"},"finish_reason":"stop"}]}

=== doctor --live ===
[OK] session / sdk / signing / live   replied 16 chars

=== streaming ===
data: {"choices":[{"delta":{"content":"一"}}]}
data: {"choices":[{"delta":{"content":"，二，三 ✨\n"}}]}

=== multi-turn ===
user: 记住数字 47 -> assistant: 47
```

也就是说 **Docker 部署整条链路（构建 → 登录 → 生成）已经跑通**，与容器环境无关。

## 顺带确认：网页的 /chat/completion 长什么样

真实 Chrome 里抓到网页自己的请求，与我们的客户端请求差异如下（但都非必须）：

- URL 多了 `a_bogus`（184 字符）与若干 web 字段（`pc_version=3.50.4`、
  `web_platform=browser`、`os=windows`、`tz_name=Asia/Shanghai`、`web_tab_id`…）
- body 多了 `client_meta` 和 `option`（`agent_mode`、`conversation_init_option` 等）
- `a_bogus` 由页面打过补丁的 `fetch` 自动追加（`bdms-sdk` 里的 `frontierSign`）
- 重放捕获的请求会得到 `710020702 system error`（签名绑定请求，不能复用）

但用**新的会话**直接走 `doubao_client`（桌面参数 + X-Bogus 签名、不带 a_bogus）
仍然成功，说明这些差异并非必需 —— 关键是会话本身有效。

## 错误码的真实含义（12-17 修正）

| 码 / 现象 | 实际原因 |
| --- | --- |
| `710022002 当前服务访问频繁` | **过期会话**也会得到它（实测）；新会话正常 |
| `710012001 登录已过期` | 会话过期（取决于请求形态/UA） |
| `710020702 system error` | 重放/非法签名的请求 |

`client.py` 的两处提示文案已按此修正（先查会话、再谈限流）。

