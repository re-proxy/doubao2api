# 登录：协议已完全复刻，服务端仍拒（3052）

## 结论先行

**客户端自己的 SDK 发同一请求，服务端同样返回 3052。**

这排除了"我复刻错了"这一整类原因。3052 不是缺字段，是对 `aid=497858` + `/passport/web/send_code/` 这个组合的风控判定。

## 已完全确认的请求（从 SDK 抓下来的原值）

```
POST /passport/web/send_code/
Content-Type: application/x-www-form-urlencoded
Accept: application/json, text/javascript
x-tt-passport-csrf-token: <cookie>
x-tt-passport-trace-id:  <8 hex>
x-tt-passport-aid-sign:  <sha256 hex>

body: mobile=<number>&type=7                ← 明文，不混淆
```

query（13 项）：

| 参数 | 值 |
| --- | --- |
| `passport_jssdk_version` | `4.4.6` |
| `passport_jssdk_type` | `normal` |
| `is_from_ttaccountsdk` | `1` |
| `aid` | `497858` |
| `language` | `zh` |
| `account_app_language` | `en-US` |
| `ts` | 今天 12:00 UTC 的秒级时间戳 |
| `biz_trace_id` | 8 位十六进制 |
| `device_platform` | `web` |
| `sign` | 见下 |
| `qs` | `""` |
| `account_sdk_source_info` | 浏览器指纹（混淆） |
| `account_sdk_source` | 同上 |

## sign 的准确算法（逐字节验证过）

```python
sign = sha256("&" + 排序后的body + "&app_key=2094abfccfceaffd24c622475fba10")
```

开头那个 `&` 是关键：签名发生在**添加 query 参数之前**，此时 query 是空串。

验证：用捕获的 body `mobile=13700000000&type=7` 计算，得到
`9a2308f3b26ef9baec5f145f2bdfe1e3664476c7247aefd63a67e7bf57221c41`，
与 SDK 输出**完全一致**。

这也解释了 `qs` 为什么是空串——签名时还没有第 11 个参数。

## account_sdk_source_info 是什么（解码后）

```
{"hardwareConcurrency":16, "webdriver":false, "chromedriver":false,
 "shelldriver":true, "plugins":0,
 "innerHeight":768, "innerWidth":1024, "outerHeight":768, "outerWidth":1024,
 "webgl":{}, "automation":{"s":"00000210","c":"0000","p":"0000000",
                           "s1":"00000000","c1":"1000","p1":"0"},
 "performance":{},
 "browser":{"t":"<毫秒时间戳>","bit_protocol":"","bit_helper":false}}
```

是**浏览器指纹**，字段名固定。我最初编造的字段名完全不对——这解释了一批失败。

## 修正过的四处错误

| 项 | 我曾用 | 真实值 |
| --- | --- | --- |
| body | 混淆后 | **明文** |
| `passport_jssdk_version` | 5.4.1 | **4.4.6** |
| `passport_jssdk_type` | lite | **normal** |
| `sign` / `qs` | 缺失 | **必需** |

## 3052 的性质

三条证据指向风控而非参数：

1. 参数齐全、签名正确（逐字节对上客户端），仍 3052
2. 用**客户端自己的 SDK** 发请求，同样 3052
3. 描述字段为空（`"description":""`），典型的拦截返回，不是字段校验提示

对比其他错误码的有用描述：
- `1003` → "手机号错误，请重新填写"
- `16` → "该应用无权限"
- `3052` → **空描述**

## 工具

| 文件 | 作用 |
| --- | --- |
| `doubao_client/passport_request.py` | 按抓包原值构造请求 |
| `signer/transport_capture.js` | 跑真实 SDK，记录三个拦截器处理后的最终请求 |
| `signer/passport_post.js` | 让 SDK 真实发 HTTP，验证服务端响应 |
| `tools/probe_final.py` | 用 Python 复刻并发送 |

## 可用的登录方式

短信这条路被风控挡住，但**Cookie 导入完全可用**，且你的会话已登录：

```
[OK] session   sessionid=yes, 42 cookies
[OK] signing   X-Bogus …
[OK] live      replied 232 chars
```
