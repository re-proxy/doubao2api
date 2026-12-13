# 实测：豆包请求的 Cookie 分布

用真实 Chrome 打开 doubao.com，登录 + 聊天，拦截全部 501 个请求。

## 总体分布

```
带 Cookie 头的请求 : 32 (6%)
不带 Cookie 的请求 : 469 (94%)
```

**94% 的请求不带 Cookie**——因为绝大多数是静态资源：

| 资源类型 | 数量 | 带 cookie |
| --- | --- | --- |
| script | 362 | 0 |
| stylesheet | 59 | 0 |
| **xhr** | **55** | **28** |
| image | 8 | 2 |
| other | 9 | 1 |
| ping | 4 | 0 |
| fetch | 3 | 1 |
| document | 1 | 0 |

## 但业务 API 几乎都带 Cookie

58 个 xhr/fetch 里 **29 个带、29 个不带**。不带的是这些：

```
POST /webid                          埋点
POST /service/2/abtest_config/       AB 配置
POST /list                           多次出现，疑似轮询
GET  /monitor_web/settings/...       监控配置
POST /vc/setting                     风控配置
GET  /obj/tcc-config-web/...         配置下发
POST /monitor_browser/collect/...    埋点上报
POST /web/r/token                    SDK token
GET  /logifier/retrieval/tasks/poll  轮询
POST /web/common
```

全是**配置、埋点、轮询**类，不需要身份。

## 关键发现：`sessionid` 根本不在业务请求里

业务请求实际携带的 cookie（按出现频率）：

```
ttwid                        ← 设备标识
passport_csrf_token          ← CSRF
passport_csrf_token_default
s_v_web_id
user_token                   ← 身份凭据
flow_cur_user_sec_id         ← 用户 ID
feishu_dpop_keypair
LARK_SUITE_ACCESS_TOKEN / LARK_SUITE_DPOP
i18next / dbx-web-theme / conversation_list_v2_group_mode / biz_trace_id
```

**`sessionid` 一次都没出现。** 真正标识身份的是 **`user_token`** 和 `flow_cur_user_sec_id`。

## 这推翻了我们的假设

| 我们原来的做法 | 实际情况 |
| --- | --- |
| 导入时**要求** `sessionid` | 网页 API 不认它 |
| `has_login()` 检查 `sessionid` | 应该检查 `user_token` |
| 文档写"必须有 sessionid" | 有 `user_token` 才行 |

本地 jar 的实测：

```
has user_token : False
has sessionid  : True     ← 有，但已过期，且上游不认
```

这就是为什么用桌面客户端导出的 42 个 cookie 调用 `/chat/completion` 一律返回
`710012001 登录已过期`——**不是过期，是缺 `user_token`**。

## 正确的抓取目标

用浏览器登录豆包后，需要的是这几个：

```
user_token                 身份
flow_cur_user_sec_id       用户 ID
ttwid                      设备
passport_csrf_token        CSRF
s_v_web_id
```

`sessionid` 是**桌面客户端**体系的凭据，网页接口不用。

## 复现

```powershell
python tools/watch_requests.py
# 登录 + 聊两句，然后读 reference/request_cookie_audit.json
```
