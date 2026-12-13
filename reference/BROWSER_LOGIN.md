# 浏览器登录：假设服务器在远程容器里

## 设计前提

服务器跑在**远程容器**里，因此：

- ❌ **不能**拉起 Chromium（这正是我们要避免的 884MB 镜像）
- ❌ 通常**没有**公网入口
- ✅ 用户浏览器可能在完全不同的网络里

`--pair` 按这三种连通性设计，**任何一层都能走通一个**。

## Cookie 导出格式：各浏览器/扩展不一样

不同工具导出的格式差别很大，导入器现在全部支持：

| 来源 | 形态 | 识别 |
| --- | --- | --- |
| DevTools → Network → Request Headers → `Cookie:` | `a=1; b=2` | ✅ |
| DevTools → Application → Cookie 表格 → Copy all as JSON | `[{"name":..,"value":..}]` | ✅ |
| **EditThisCookie / Cookie-Editor** 导出 | 同上（带 secure/httpOnly/sameSite） | ✅ |
| **Puppeteer / Playwright storageState** | `{"cookies":[...],"origins":[]}` | ✅ |
| **Get cookies.txt LOCALLY** | Netscape，7 列 Tab 分隔 | ✅ |
| 部分扩展的纯列表 | `name<TAB>value` | ✅ |
| Copy as cURL | `curl ... -H "Cookie: ..."` | ✅ |
| `document.cookie` 输出 | `a=1; b=2` | ✅ |

**注意：这些格式里绝大多数都不含 `sessionid`**，
因为它是 `HttpOnly`（实测：36 个 cookie 里 22 个是 HttpOnly，包括 `sessionid`）。

所以**只有两条路能拿到完整会话**：

1. **浏览器自动化**（Playwright/CDP 读 context.cookies）—— 唯一能拿到 HttpOnly 的方式
2. **DevTools → Network → 某个请求的 `Request Headers` → 复制整行 `Cookie:`**
   —— 浏览器会把它自动带上，所以这一行是完整的

`document.cookie` 和大多数扩展导出**拿不到 `sessionid`**，导入后会缺关键字段。

## 三种连通性，两种落地方式

### 方式一：浏览器能访问服务器

```powershell
python -m doubao_client login --pair --pair-port 9555
```

命令会**自己绑定监听**，然后打印：

```
监听地址：http://0.0.0.0:9555
方式一 · 浏览器能访问本服务时，打开这个地址：
  http://<ip>:9555/login/browser?token=...
```

容器部署要告诉它对外地址：

```powershell
$env:DOUBAO_PUBLIC_URL = "https://doubao.example.com"
python -m doubao_client login --pair
```

### 方式二：浏览器完全连不上

```powershell
python -m doubao_client login --pair
```

它会顺手写出一个**自包含的 HTML 文件**：

```
已把页面写到 F:\...\doubao-login-f0c98468.html
```

把这个文件拿到你自己的电脑上，**双击用浏览器打开**（`file://`，不需要任何服务器），
登录豆包、粘贴 Cookie，页面会生成一段 base64 文本。把文本复制回服务器：

```powershell
python -m doubao_client login --import-blob "eyJ0b2tlbiI6..."
```

离线模式下页面**不会发起任何网络请求**（代码里 `if (OFFLINE) return;` 在 fetch 之前）。

## 为什么不用浏览器自动化

| 方案 | 镜像 | 远程容器可用 | 被风控概率 |
| --- | --- | --- | --- |
| 容器内 Chromium | ~884 MB | ✅ 但要装浏览器 | 高（`webdriver: true`） |
| `--pair` 方式一 | 0 | ✅ | 低（用户真实浏览器） |
| `--pair` 方式二 | 0 | ✅ | 最低 |

## 命令一览

```powershell
# 远程容器，浏览器可达
python -m doubao_client login --pair

# 远程容器，浏览器不可达（推荐：把生成的 html 拷到本机打开）
python -m doubao_client login --pair
python -m doubao_client login --import-blob "<粘贴>"

# 只在这台机器有桌面浏览器时才有意义（不适用于远程容器）
python -m doubao_client login --browser
```

## 安全

- 令牌一次性、10 分钟有效、32 字节随机
- `/login/collect` 用令牌鉴权，不是靠 loopback——因为它本来就要被外部访问
- 会话不经任何第三方
