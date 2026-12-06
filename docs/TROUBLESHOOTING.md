# 出问题了看这里

原则：**每一种失败都要能一眼判断"等一等"还是"该重建了"**。
所有错误都带 `type`（机器可读）和 `hint`（人读的下一步），服务端错误体长这样：

```json
{"error": {"type": "risk_control", "code": 710022002,
           "message": "upstream rejected the request with risk control (code 710022002)",
           "hint": "Likely a stale signing SDK, not a rate limit: this was the first request…"}}
```

先跑这一条，八成问题它自己就说清楚了：

```bash
python -m doubao_client doctor          # 加 --live 会真发一次请求（占额度）
```

```
doubao2api-client doctor

  [OK  ] session   device_id=example-device-id cookies=3 sessionid=no
  [OK  ] sdk       webmssdk.js (161437 bytes, sha256 5aaa18162d5a028c…)
  [OK  ] signing   X-Bogus f8GusW4Bdgk0ZGKc
```

---

## 症状 → 判断 → 处理

### 1. `risk_control` / `710022002`，**而且这是冷启动后的第一个请求**

**这是 SDK 过期，不是限流。** 刚启动、没发过请求，不可能触发突发限制。

```bash
python tools/fetch_sdk.py --check
```

自检失败（`X-Bogus` 出不来或为空）就说明客户端换了 `webmssdk`：

```bash
# 去官方下载页看当前版本号，然后：
python tools/fetch_sdk.py --version <新版本> --force
python tools/fetch_sdk.py --check        # 应重新 OK
```

重建只换 `signer/vendor/webmssdk.js`，业务代码不用动，容器重启即可。
**这是唯一需要人工介入的常规故障。**

### 2. `risk_control` / `710022002`，**在连续多次请求之后**

这是突发限流，按 IP 计，实测**约 63 分钟**才恢复。

* 等；期间改参数、换 `device_id`、换 IP 之外的任何操作都无效；
* 恢复后把间隔调大：`DOUBAO_MIN_INTERVAL=3`（默认 1 秒）；
* 如果请求频率明明很低还持续触发，回到情况 1 去查 SDK。

判断依据已经在 `hint` 里：客户端会看"是不是本次进程的第一次请求 / 距上次成功是否超过 10 分钟"。

### 2b. `risk_control` / **`710022004`** —— 更重的限流，不是验证码

先把话说清楚：**上游响应体里写的是 `rate limited`**。所以它是限流，只是比
`710022002` 更重、更持久。

实测排除过：

| 尝试 | 结果 |
| --- | --- |
| 静置 1 小时 46 分 | ❌ 仍 710022004 |
| 重新在真浏览器登录、导出全新 Cookie 再导入 | ❌ 仍 710022004 |
| 换浏览器指纹（Firefox UA + `web_platform=browser`） | ❌ 仍 710022004 |
| 检查签名 SDK | ✅ 正常，`X-Bogus` 照出 |

所以**不是**签名问题、**不是** Cookie 过期、**也不是**滑块验证码。
结论：这个账号/IP 被施加了较长时间的限流。

处理办法：

1. 用普通浏览器登录同一账号，**正常聊几句**（分散在几分钟里），把账号“养”回来；
2. 重新导出、导入 Cookie：
   ```powershell
   python -m doubao_client login --cookie-file curl.txt
   ```
3. 再跑 `python -m doubao_client doctor --live`（一次就够，别连发）。

> 如果持续一整天都是 `710022004`，就把这个账号当作**暂时不能用于自动化**——
> 这不是代码能修的。项目的错误提示已按此含义改写，避免误导成"该重建 SDK 了"。

### 3. `signer_broken`

签名侧车起不来或 SDK 文件缺失。

| 现象 | 处理 |
| --- | --- |
| `sdk missing: …/signer/vendor/webmssdk.js` | `python tools/fetch_sdk.py --version <ver>` |
| `signer sidecar exited with code 1` | 端口被占；或没装依赖：`npm install --prefix signer` |
| `node: command not found` | 装 Node ≥ 18 |
| 自检通过但服务仍报错 | 看 `node signer/selftest.js` 的原始输出 |

### 4. `not_logged_in` / `710012000 Invalid User ID`

没有登录态，或 `ttwid` 失效（客户端会自动换新 `ttwid` 重试一次，仍失败就是这个）。

```bash
python -m doubao_client serve          # 浏览器开 /login 走手机号+短信+滑块
# 或者导入浏览器 Cookie：
python -m doubao_client login --cookie-file curl.txt
```

### 5. 能回答，但没有思维链 / 记不住上文

不是故障，是**匿名态的能力边界**：只有 `ttwid` 时快速档可用，但没有 `10040` 思维块，
上游只回 `conversation_id=0`。登录后才有。

### 6. 中文乱码

上游 SSE 不带 charset，`requests` 会按 latin-1 解码。已修（`client._iter_lines_utf8`）；
如果你自己写了调用方，记得强制 UTF-8。

### 7. 服务起不来 / 端口不通

* 容器内要 `DOUBAO_HOST=0.0.0.0`（默认 `127.0.0.1` 只监听回环）；
* 登录页跨主机访问要带 `?key=<DOUBAO_API_KEY>`，否则 401（登录接口默认只允许回环）。

---

## 建议挂的告警

按 `type` 分类，不要按 HTTP 状态码：

| `type` | 该做什么 |
| --- | --- |
| `signer_broken` | 立即告警——部署坏了 |
| `risk_control` + 冷启动 | 立即告警——**该重建 SDK 了** |
| `risk_control` + 有历史成功 | 慢告警——限流，等就好 |
| `not_logged_in` | 提醒登录，不用叫醒人 |

## 自检清单（重建 SDK 之后）

```bash
python -m doubao_client doctor --live
```

四项全 OK 再上线：`session` / `sdk` / `signing` / `live`。
