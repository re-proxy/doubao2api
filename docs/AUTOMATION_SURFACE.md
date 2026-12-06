# 客户端里的「操作电脑 / 浏览器」能力（离线调研）

`app/task-mode-resource/python-packages/` 里有客户端**自带的完整 Python 源码**（不是压缩混淆的）。
这比从 JS 里猜可靠得多：不需要发任何请求，直接读就能知道豆包桌面端能做哪些自动化。

> 这些是厂商未公开的私有 SDK。本文件只做**能力清单与协议结构**的记录，
> 不复制其实现代码，也不把它当作本项目的一部分分发。

## 1. 包结构

| 包 | 文件 | 作用 |
| --- | --- | --- |
| `aha_browser_use` | 15 个 .py，200 KB | **浏览器操作 API**（50 个工具，见下） |
| `seed_browser_use` | 2 个 | 上面那套的门面（GAC profile 绑定） |
| `seed_computer_use` | 1 个 | **桌面操作**（Windows 键鼠/截图），转发到 `gac_runtime` |
| `seed_computer_use_ax` | 1 个 | macOS 辅助功能树（Accessibility）版本 |
| `gac_runtime` | 83 个 .py | 运行时：传输、命令编解码、设备/单元抽象 |
| `aha_browser_use_speedup` | 3 个 | 加速/代理层 |

`gac_runtime` 内部：`browser/`(38 py)、`computer_use/`(15)、`computer_use_ax/`(6)、
`transport/`(11)、`modules/`(4)。核心文件 `wire.py` 206 行、`envelope.py` 647 行、`cell.py` 461 行。

## 2. 浏览器能力：50 个工具

`aha_browser_use/_routes.py` 里注册了 50 个路由（源码自带断言：`len(PUBLIC_TOOLS) != 50` 就抛错），
全部可通过 `bu.<name>(...)` 调用。

| 分类 | 工具 |
| --- | --- |
| **观察页面** | `snapshot`、`get_page_text`、`read_all`、`text`、`get`、`find`、`page_info`、`current_tab`、`list_tabs` |
| **交互** | `click`、`click_xy`、`left_double`、`right_single`、`hover`、`type`、`select`、`drag`、`hotkey`、`press_key`、`scroll`、`scroll_into_view`、`upload`、`upload_file` |
| **导航** | `navigate`、`new_tab`、`switch_tab`、`close_tab`、`ensure_real_tab`、`resync` |
| **等待** | `wait`、`wait_for_load`、`wait_for_element`、`wait_for_network_idle` |
| **提取** | `extract_content`、`content_export`、`console_messages`、`network_requests`、`http_get` |
| **截图/下载** | `screenshot`、`download`、`wait_for_download` |
| **底层** | `js`、`cdp`、`raw_cdp`/`send_cdp`、`iframe_target`、`handle_dialog`、`click_and_handle_dialog` |
| **扩展** | `webmcp_tools`、`webmcp_call`、`install_executor`、`make_ref` |

这套 API 还带着一整套工程化细节，说明它面向真实自动化：

* **元素引用**：`Ref` / `RefList` / `CssLocator`，并有 `StaleRefError`、`ERR_REF_STALE`、`ERR_REF_SHAPE`
  —— 页面变了旧引用会明确报错，不会点错地方；
* **错误码分类**：`ERR_NAV_WAIT`、`ERR_SELECT_AMBIGUOUS`、`ERR_DOWNLOAD_TIMEOUT`、
  `ERR_READ_LIMIT`、`ERR_EXTRACT_TYPES`、`ERR_COORDINATE_SPACE`、`ERR_SCROLL_AMOUNT` 等；
* **快照编码**：`_snapshot.py`(30 KB) 把 DOM 压缩成可读文本，`format_snapshot` / `find`；
* **CDP 白名单**：`_native.py` 只放行必要方法（`Page.getLayoutMetrics`、`DOM.setFileInputFiles` 等），
  并单独记录哪些是**变更类**（`_CDP_MUTATIONS`）。

**对本项目的意义**：滑块/风控之外，真正值钱的「客户端比网页强」就在这——
网页版只能发消息，客户端能**操作浏览器和桌面**。

## 3. 桌面能力（computer use）

`seed_computer_use` 转发到 `gac_runtime.computer_use`，Windows 实现位于
`gac_runtime/modules/computer_use_windows.py`（注释写明 "Windows Computer Use command schema
(GAC protocol version 1)"），macOS 走 `computer_use_ax.py`（Accessibility Tree）。
公开的键鼠操作对应客户端里的 `pip_main.exe`（产品名"豆包操作电脑"）。

## 4. 传输协议（如果要自己复刻）

命令不是 HTTP，而是自有二进制帧：

```
GacCommand(module_id=1, command=15)  ← 浏览器操作
  payload = {"schemaVersion":1, "operation":"<工具名>", "params":{...}, "pageId":"..."}
  序列化: write_str(JSON)              （gac_runtime/wire.py）
  响应:   {payload: JSON 字符串, binary: bytes}
```

`operation` 就是第 2 节里的工具名；`binary` 用于截图等二进制返回。

## 5. 为什么没有继续做下去

复刻这条链路需要**客户端宿主进程**（它负责持有浏览器、分发 GAC 命令、跑
`run_helper.exe` / `sbox`），本质上等于在服务器上跑客户端本体。
这与本项目「无浏览器、纯 HTTP」的定位冲突，也与 Docker 无头部署相悖。

所以这里的定位是**记录清楚、留作后续**：如果哪天要做「让豆包替你操作网页」，
这份清单就是起点；而当前的对话 API 不依赖它。

## 6. 复核方法

```powershell
python tools\survey_automation.py        # 离线汇总：包结构、公开工具、入口文件
```

```powershell
# 直接看源码（只读，不会执行）
Get-ChildItem F:\Doubao_sandbox\app\task-mode-resource\python-packages\aha_browser_use
Get-Content F:\Doubao_sandbox\app\task-mode-resource\python-packages\aha_browser_use\_routes.py
```
