# 验证码登录：排查完毕，未打通

## 一句话

四条路由、两种会话、十种字段组合、三种 body 形态，全部试过。
**每条路由都以自己的方式拒绝，且都不是"换一个字段就能过"的类型。**

## 实测矩阵（真实传输层发请求，非复刻）

| 路由 | 已登录会话 | 匿名会话 | 判定 |
| --- | --- | --- | --- |
| `/passport/web/send_code/` | `3052` | `3052` | 风控，描述为空 |
| `/passport/aff/web/mobile/send_code/` | `4` | `4` | 参数层 |
| `/passport/mobile/send_code/` | `16` | `16` | 应用白名单 |
| `/send_activation_code/` | SPA HTML | — | 需 baseURL 上下文 |

**会话状态不是变量**（匿名与已登录完全一致）。

## P0 路由的字段穷举（唯一还在参数层的）

```
mobile only            -> 4 参数错误
mobile + type 7        -> 4
mobile + type 1        -> 4
mobile + type 6        -> 4
mobile + type 34       -> 4
+ area_code 86         -> 4
+ is6Digits 1          -> 4
+ service doubao       -> 4
+ app_id 497858        -> 4
+ subject_name         -> 4
+ mobiles              -> 4
```

全部仍是 `4`。它要的字段不在我枚举的范围里，而 bundle 里 aff 服务的构造代码
（`affRegister.sendMobileCode`、`affForgetPwd.sendMobileCode`）我已经全部读过，
字段就这些。

## body 形态对比

| 形态 | 线上内容 | 结果 |
| --- | --- | --- |
| 明文对象 | `mobile=...&type=7` | `3052` |
| 明文字符串 | `mobile=...&type=7` | `3052` |
| 混淆字符串 | `mix_mode=1&mobile=<hex>&type=<hex>` | `3052` |

三种一致，说明 body 形态不是变量。

## 纠正我先前的错误结论

**`1003` 不是"手机号不可用"。** 它出现在一次 body 被字符化的坏请求里
（传输层把字符串按索引编码成 `0=m&1=i...`）。

用正确 body 时，`r8` 一律 `3052`，且**与号码内容无关**：

| 输入 | 结果 |
| --- | --- |
| `13700000000`（格式正确） | 3052 |
| `1370000`（太短） | 3052 |
| `137abc0000`（含字母） | 3052 |
| 空值 | 3052 |

相同响应说明服务端没有在读这个字段。

## 客户端侧已完全复刻（这部分是确定的）

| 项 | 值 | 验证方式 |
| --- | --- | --- |
| 签名 | `sha256("&" + 排序body + "&app_key=" + KEY)` | 与 SDK 输出逐字节一致 |
| jssdk 版本/类型 | `4.4.6` / `normal` | 从 SDK 抓取 |
| 指纹 | `account_sdk_source_info` | 解码出真实结构 |
| aid / appKey | `497858` / 包内硬编码 | 网页端也是 497858 |

## 工具清单（signer/）

| 文件 | 作用 |
| --- | --- |
| `transport_capture.js` | 跑真实 SDK，记录三拦截器处理后的最终请求 |
| `passport_post.js` | 让 SDK 真实发 HTTP |
| `route_sweep.js` | 四路由 × 两 type 横评 |
| `aff_fields.js` | P0 字段穷举 |
| `body_forms.js` | 三种 body 形态对比 |
| `format_test.js` | 同路由不同格式号码 |
| `desktop_login.js` | 五个服务的 sendCode 全调 |
| `check_registered.js` | 直接问号码是否注册 |

Python 侧：`tools/probe_final.py`、`probe_anon.py`、`probe_format_diff.py`。

## 可用的路径

Cookie 导入，已验证可用：

```
[OK] session   sessionid=yes, 42 cookies
[OK] signing   X-Bogus …
[OK] live      replied 232 chars
```

## 如果还要继续

方向上只剩两种可能，都需要客户端包体之外的信息：

1. **接口级授权凭证**——`check_mobile_registered` 返回 `16` 但 `send_code` 返回
   `3052`，说明授权粒度是接口级的。bundle 里没有这个凭证，它由服务端下发。
2. **真实浏览器指纹**——`webgl`/`canvas` 在无头环境里始终是空值，而服务端可能
   比对完整指纹。

两条路都指向"在真实浏览器里跑一次"，与最初 headless Docker 的要求冲突。
