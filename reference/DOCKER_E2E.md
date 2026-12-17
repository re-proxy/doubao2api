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

## 生成：仍然被上游挡

容器内用这份网页 jar 试了三种 `/chat/completion` 形态：

| 形态 | 结果 |
| --- | --- |
| 裸请求 / web 参数（无浏览器 UA） | `710012001 登录已过期` |
| 浏览器 UA + web 参数 | `710022002 当前服务访问频繁，请稍后重试` |
| 容器 `/v1/chat/completions`（桌面参数 + X-Bogus 签名） | `710022002` |

所以登录态已经在容器里正确建立，**卡点在 `/chat/completion` 的上游限流**，
与 Docker 环境、凭据无关。
