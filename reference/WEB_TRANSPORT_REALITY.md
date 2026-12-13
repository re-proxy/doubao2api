# 实测：网页消息走的是 IM 协议，不是 /chat/completion

用真实 Chrome 登录后自动发送一条消息，记录**全部** POST 请求。

## 发送后实际发生的请求

```
[  0.3s] POST /im/message/send_rate_limit   ← cmd 2260，限流检查
（之后没有任何生成请求）
```

20 秒内只有 `send_rate_limit`，**没有 `/chat/completion`**。

## 直接调用该端点（用同一份网页凭据）

```json
POST /im/message/send_rate_limit
{"cmd":2260,"uplink_body":{"check_message_send_rate_limit_uplink_body":{}},
 "sequence_id":"...","channel":2,"version":"1"}

→ {"status_code":0,"status_desc":"OK",
   "downlink_body":{"check_message_send_rate_limit_downlink_body":
                    {"is_limit":false,"limit_time":0}}}
```

**限流未触发，IM 通道工作正常。**

## 同一份 jar 调用 /chat/completion

```
HTTP 200
id: 0 event: SSE_HEARTBEAT data: {}
id: 0 event: STREAM_ERROR data: {"error_code":710022002,
        "error_msg":"当前服务访问频繁，请稍后重试","extra":{"ack":"1"}}
id: 1 event: SSE_REPLY_END data: {"end_type":3}
```

## 结论：两条通道是独立的

| 通道 | 状态 | 说明 |
| --- | --- | --- |
| `/im/*` | ✅ `status_code: 0` | 通用 IM 协议，未被限流 |
| `/chat/completion` | ❌ `710022002` | **服务端限流**，与凭据无关 |

关键点：**`710022002` 不是「登录问题」，也不是「参数问题」，而是这条通道的服务端限流。**

之前把它误判为「会话过期」是错的——空 jar、42 cookie、16 cookie 的网页 jar 都返回同一个码，是因为限流是按其他维度算的（IP / 设备 / 账号频次）。

## 这解释了全部历史现象

| 时期 | 我看到的 | 真相 |
| --- | --- | --- |
| 12-05 | 能用，只有 1 次成功 | 那次是限流窗口内的漏网 |
| 12-06 | `710022004`，等 2 小时无效 | 限流持续，不是等就能好 |
| 12-13 | `710012001` 登录已过期 | 桌面 jar 缺 `user_token` |
| 现在 | `710022002` 当前服务访问频繁 | 网页 jar，凭据对，但通道被限 |

## 仍然成立的发现

网页版的业务请求确实需要一个**网页凭据**（`user_token`），不是 `sessionid`。
这一点从 501 个真实请求的 cookie 分布得到确认。

但**拿到正确凭据之后，`/chat/completion` 仍然被限流**——这是服务端策略，
不是客户端能绕过的。

## 可复现

```powershell
python tools/watch_requests.py      # 501 个请求 + cookie 分布
python tools/capture_all.py         # 发送消息时的全部 POST
python tools/probe_im_send.py       # 直接调 IM 端点和 /chat/completion 对比
```
