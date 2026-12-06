## 0. 登录：协议已完全复刻，卡在「应用身份」

### 已 100% 确认的（都用客户端自己的代码验证过）

**1. 请求体混淆** —— 跑 SDK 得到，与我的实现逐字节一致：

```js
lO.MF({mobile:"13800000000", type:7}, ["mobile","type"])
→ {mix_mode:1, mobile:"34363d3535353535353535", type:"32", fixed_mix_mode:1}

// i() = UTF-8字节 → 每字节 XOR 5 → hex
obfuscate("1") = "34"   (0x31^5)
```

`doubao_client/passport_mix.py`，10 个测试，往返验证。

**2. 请求配方** —— transport factory `uG`：

```
Content-Type: application/x-www-form-urlencoded
Accept: application/json, text/javascript
x-tt-passport-csrf-token: <cookie passport_csrf_token>
query: passport_jssdk_version=5.4.1, passport_jssdk_type=lite,
       is_from_ttaccountsdk=1, aid, language, account_app_language
```

**3. 请求签名** —— `uz` 的签名中间件（仅当 `appKey` 与 `aid` 同时存在）：

```js
ts   = 今天 12:00 UTC 的秒级时间戳
key  = pbkdf 循环: i = HMAC(ts, utf8(prev) + appKey + counter); 取 32 字节
msg  = `aid=${aid}&path=${path}&ts=${ts}`
sign = HMAC-SHA256(key, msg).hex()
→ header `x-tt-passport-aid-sign`, query `ts`
```

客户端硬编码：`aid: 497858`、`appKey: "2094abfccfaeaffd24c622475fba10"`
（`bizpak/e07637_8378.js`、`e09887_10628.js`）。
已实现为 `doubao_client/passport_sign.py`。

**4. 路径改写** —— acrawler 初始化时：

```js
enablePathList: [...r8, ...P0, ...x8, "/passport/"]
urlRewriteRules: Object.values(x8).map(e => [e, `/passport/sso${e}`])
```

即 `x8` 的路径要改写成 `/passport/sso<path>`。

### 三张路由表 = 三个服务

| 表 | 路径 | 服务 |
| --- | --- | --- |
| `P0.SEND_MOBILE_CODE` | `/passport/aff/web/mobile/send_code/` | 联盟/商业化 |
| `oO.SEND_MOBILE_CODE` | `/passport/mobile/send_code/` | 应用内 |
| **`x8.MOBILE_CODE_URL`** | **`/passport/send_activation_code/`** | **web 登录（`J0h`）** |

`J0h` 的登录类原文：

```js
baseSendMobileCode(e) {
  let { mobile, type, ...o } = e,
      s = MF({ mobile, type, ...o }, ["mobile", "type"]);
  return this.request({ url: n.x8.MOBILE_CODE_URL, method: "POST", data: s });
}
```

### 实测：全部返回应用级拒绝

| 路径 | 混淆体 | +jssdk参数 | +签名 | 结果 |
| --- | --- | --- | --- | --- |
| `/passport/send_activation_code/` | ✅ | ✅ | ✅ | `16 该应用无权限` |
| `/passport/sso/send_activation_code/` | ✅ | ✅ | ✅ | `16 该应用无权限` |
| `/passport/web/send_code/` | ✅ | ✅ | ✅ | `1003 手机号错误` |
| `/passport/aff/web/mobile/send_code/` | ✅ | ✅ | ✅ | `4 参数错误` |

三个不同的错误码说明**参数层已经全对**，四个路径都停在应用身份上：
`x8` 那组接口要的是**网页应用的 aid**，而客户端里硬编码的是 `497858`（桌面端）。

### 为什么不能靠静态分析继续

`aid` 是 `WebInterfaceSdk` 的**构造参数**，由调用方传入。包体里只有一处硬编码
（`e07637`/`e09887` 的 `new t({aid:497858, appKey:...})`），那是**桌面端**的配置。
网页端用哪个 aid，取决于网页运行时下发的配置，包体里没有。

### 可行的收尾

1. **Cookie 导入**（完全可用，无阻塞）：
   `python -m doubao_client login --cookie-file curl.txt`
2. 若要走短信：从 `www.doubao.com` 登录页的 JS 里取它的 `aid`（页面配置注入），
   替换 `passport_sign.AID` 与 query 里的 `aid` 后重试。
   `tools/probe_sso.py` 已支持逐 aid/路径试验。

