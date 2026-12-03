# 隐私与本地数据

这个工具会用**你自己的**豆包账号登录，因此它手里会有等价于"已登录浏览器"的凭据。
下面是完整的数据地图：什么落在本地、落在哪、谁能读、什么会出网、怎么清掉。

## 1. 落在本地的数据

| 文件 | 内容 | 位置 | 权限 |
| --- | --- | --- | --- |
| `.doubao_session.json` | Cookie jar（`sessionid`、`ttwid`、`passport_csrf_token`…）+ 设备身份（`device_id`、`tea_uuid`）+ 时间戳 | 默认项目根目录（已 gitignore）；可用 `DOUBAO_SESSION_FILE` 指到 `%LOCALAPPDATA%\doubao2api\session.json` 这类私有目录 | 以 `0600` 创建；Windows 上再尝试 `icacls /inheritance:r /grant:r <你>:F` 只授权当前账户 |
| `login_qr.png` | 登录二维码截图 | 项目根目录（`tools/qr_watch.py` 每次刷新覆盖） | 普通文件，登录成功后可直接删 |
| 终端输出 | 只打印 cookie **名字与长度**，从不打印值；日志不记录查询串 | — | — |

> **ACL 的诚实说明**：收紧权限需要 `WRITE_DAC`。在受限令牌（沙箱 / AppContainer）里跑时拿不到，
> 此时写入会**如实警告**而不是假装成功。请用普通终端执行一次：
>
> ```powershell
> python -m doubao_client harden
> # 或者直接：
> icacls ".doubao_session.json" /inheritance:r /grant:r "%USERNAME%:F"
> ```
>
> 更稳的做法是让会话文件一开始就不在仓库/工作区里：
> `$env:DOUBAO_SESSION_FILE="$env:LOCALAPPDATA\doubao2api\session.json"`（用户目录默认只有你本人可读）。

除此之外**没有任何持久化**：不写注册表、不写 `%APPDATA%`、不装服务、不缓存对话内容。
进程退出后内存里的东西就没了。

## 2. 什么会出网

| 目标 | 用途 |
| --- | --- |
| `https://www.doubao.com` | 唯一的业务上游：对话、登录、passport |
| `https://ttwid.bytedance.com` | 仅当 `GET /www.doubao.com/chat/` 没拿到 `ttwid` 时的兜底注册（同属字节域名） |
| `http://127.0.0.1:<port>` | 本地签名侧车（Node + jsdom 跑客户端自带的 `webmssdk`），**不出机器** |

没有遥测、没有崩溃上报、没有第三方 CDN、没有"检查更新"。想核对就搜：

```powershell
git grep -n "https\?://" -- "*.py" "*.js"
```

只应出现上面这三个主机（外加测试里的 `example.invalid` 占位符）。

## 3. 仓库侧保证

* `.gitignore` 覆盖：`.doubao_session.json`、`*session*.json`、`cookies/`、`*.cookie`、`login_qr.png`、`.env*`、`*.pem`/`*.key`、`build/`、`node_modules/`、`*.log`；
* 仓库**不含**任何真实凭据、设备号、二维码；示例一律是 `sessionid=xxx` 这类占位符；
* 字节的 `webmssdk`（`signer/vendor/webmssdk.js`）**不入库**，由 `tools/extract_assets.py` 从你本地的客户端副本还原；
* 访问日志只记录 `方法 + 路径 + 状态码`，**丢弃查询串**（`/login/status?ticket=…` 不会落日志）；
* 扫码登录页与登录接口**只允许回环地址**访问（`127.0.0.1`/`::1`），即使设置了 `DOUBAO_API_KEY` 也不会把登录口暴露给局域网。

## 4. 自查

```powershell
# 会话文件确实被忽略了吗？（应输出 .gitignore 中的规则行）
git check-ignore -v .doubao_session.json login_qr.png

# 跟踪的文件里有没有残留凭据？（应无输出）
git grep -nE "sessionid=[A-Za-z0-9]{8,}|ttwid=[0-9A-Za-z%]{8,}|Bearer [A-Za-z0-9]{8,}"

# 历史上（含已删除文件）有没有误提交过状态文件？（应无输出）
git log --all --pretty=format: --name-only --diff-filter=A | Sort-Object -Unique |
  Select-String "session|cookie|token|\.png$"

# 会话文件的 ACL 是否真的只剩你一个账户？（含继承项）
python -m doubao_client harden          # 收紧；失败会打印 icacls 命令
(Get-Acl .doubao_session.json).Access | Select-Object IdentityReference, FileSystemRights, IsInherited
```

## 5. 清理 / 注销

```powershell
# 本地登出（删掉凭据即可，服务端会话不受影响）
Remove-Item .doubao_session.json, login_qr.png

# 想彻底下线：登录 doubao.com → 设置 → 退出登录 / 管理登录设备
```

如果这台机器不是你独占的，把会话文件放到你自己的加密目录，并设
`$env:DOUBAO_SESSION_FILE="D:\secure\doubao_session.json"`。

## 6. 已知边界（诚实说明）

* 服务端仍然知道你是谁——这只是客户端互操作，不是匿名化工具；
* `sessionid` 泄露等价于账号被登录，**不要**把它贴进 issue、日志、CI；
* 本工具依赖对方的风控与协议现状，随时可能失效；它不绕过付费与配额。
