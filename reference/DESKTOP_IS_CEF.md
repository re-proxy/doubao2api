# 桌面客户端是 CEF/Chromium 外壳：登录在它自己的浏览器里完成

## 直接回答：它会拉起浏览器吗

**不会拉起外部浏览器。它自己就是浏览器。**

证据（`tools/probe_cef.py`，扫描随包发布的二进制）：

| 文件 | 大小 | 命中 |
| --- | --- | --- |
| `Doubao.dll` | 319.5 MB | **Blink 162 / V8 66 / Chromium 55 / electron 48 / CEF 14 / renderer process 3** |
| `Doubao.exe` | 5.3 MB | Chromium 1 |
| `libGLESv2.dll` | 7.5 MB | ANGLE（Chromium 的 GL 层） |
| `resources.pak` | 14.1 MB | Chromium 资源包 |
| `doubao_100_percent.pak` | 2.5 MB | Chromium 缩放资源 |
| `doubao_200_percent.pak` | 3.6 MB | 同上 |

外加 `Doubao_browser_proxy.exe` / `Doubao_proxy.exe` / `ghelper.exe` ——
Chromium 多进程架构的典型辅助进程。

**结论：登录页是在客户端内嵌的 Chromium 里渲染的**，跟 Chrome 打开
`www.doubao.com` 是同一套引擎、同一套指纹。所以它不需要、也不会去启动外部浏览器。

## 这解释了我们撞的每一堵墙

| 我们遇到 | 原因 |
| --- | --- |
| `3052` 空描述 | 请求不带真实浏览器上下文，在解析 body 之前就被拒 |
| `16 该应用无权限` | 应用级授权，绑定 CEF 环境 |
| 无头环境 `webgl: {}` | 客户端里有 ANGLE + 真实 GPU 上下文，我们没有 |
| `get_client_cert` 能通 | 它是握手入口，故意对裸 HTTP 开放 |

## 附带发现：ticket_guard 握手可用

`/passport/ticket_guard/get_client_cert/` 返回 `success`，给出：

```
server_cert                            1618 chars
server_sn                              48 chars
x-tt-session-dtrait-version            0
x-tt-session-dtrait-pk1                <base64 RSA 公钥>
x-tt-session-dtrait-pk1-version        d1
x-tt-session-dtrait-fe-url-version     1.0.29
```

带上这些会话头重试 `send_code`，仍是 `3052`。所以证书层不是唯一缺的东西，
它只是完整浏览器上下文的一部分。

bundle 里的注册信息（模块 `e06377_7118`）：

```js
cz: "/passport/ticket_guard/get_client_cert/"
zq: "dtrait-sdk/s_sdk_server_cert_key"     // 本地缓存 key
uc: { <RSA 公钥>, edgeVersion: "d0", dTraitVersion: "0" }
Mr: 3000                                    // 超时
```

## 对项目的影响

既然登录发生在 CEF 内部，**纯 HTTP 复刻注定走不通**——缺的不是某个字段，而是
整个浏览器运行时（Blink + V8 + ANGLE + CEF 进程树）。

真正可行的三种方案：

| 方案 | 依赖 | 适配 Docker |
| --- | --- | --- |
| **Cookie 导入**（当前可用） | 无 | ✅ 完全适配 |
| Playwright 跑一次登录导 cookie | Chromium | ⚠️ 需要 headless Chromium 镜像 |
| 直接驱动随包的 `Doubao.dll` | Windows + 客户端 | ❌ 与 Linux Docker 冲突 |

方案一已经验证可用，方案二是折中，方案三与本项目目标不符。
