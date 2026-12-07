# 浏览器登录：三种连通性场景

## 先纠正一个说法

`--pair` 不是"回调"。**方向是浏览器主动连服务器**，不是服务器连浏览器。

```
浏览器打开的页面       http://server:9090/login/browser?token=xxx
                              ↑ 页面本身就来自服务器
页面里的代码           fetch('/login/collect')      ← 相对路径
                              ↓ 解析为
                       http://server:9090/login/collect
```

因为是**相对路径**，它必然指向"提供这个页面的那台机器"。
所以前提是：**浏览器能访问服务器**。

如果服务器根本不可达，页面就打不开——不是回调失败，是连门都进不去。

## 三种场景，三种方案

| 场景 | 方案 | 需要什么 |
| --- | --- | --- |
| 浏览器与服务器同机 | `--pair` | 无 |
| 远程 Docker，端口可达 | `--pair`（设 `DOUBAO_PUBLIC_URL`） | 端口映射或公网域名 |
| **完全不可达（跨设备、无隧道）** | **`--import-blob`** | **无，纯复制粘贴** |

## 方案三：离线转移（无需任何连通性）

这是跨物理设备唯一可靠的路径。

浏览器侧：
1. 打开任一可用的页面副本（或直接用浏览器登录豆包）
2. 登录后取出 Cookie
3. 页面会生成一段 base64 文本

服务器侧：
```powershell
python -m doubao_client login --import-blob "eyJ0b2tlbiI6..."
```

blob 是 base64(JSON)，含 `token` + `device_id` + `cookies`，可安全穿过聊天软件、
终端、剪贴板，并且容忍首尾空白和换行。

## 为什么不能用更"自动"的方式

想要真正无需人工的跨设备传输，只有两条路：

| 方式 | 问题 |
| --- | --- |
| 服务器主动连浏览器 | 浏览器不在服务器网络上，且没有公网入口 |
| 第三方中转（pastebin 之类） | 把活会话交给第三方，安全性更差 |

复制粘贴一段 base64，是安全性和可行性的最佳平衡点。**把活会话发给第三方服务
换取"自动化"，是我不愿意做的设计。**

## 页面读不到 sessionid 的原因

`sessionid` 是 HttpOnly，`document.cookie` 看不到它。这是浏览器的安全设计，
不是我们的 bug。所以页面只能请你从 DevTools 的 Request Headers 里复制整行
`Cookie:`，或者用页面上给出的 `document.cookie` 片段（当它恰好包含所需字段时）。

## 命令一览

```powershell
# 1. 同机或可达：浏览器完成，自动回传
python -m doubao_client login --pair

# 2. 服务器有浏览器：由服务器拉起本机 Chrome
python -m doubao_client login --browser

# 3. 跨设备 / 不可达：粘贴一段文本
python -m doubao_client login --import-blob "<粘贴>"

# 4. 最原始：粘贴 Cookie 字符串
python -m doubao_client login --cookies "sessionid=...; ttwid=..."
```
