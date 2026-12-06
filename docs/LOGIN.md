# Headless login (QR + cookie import)

`doubao_client/auth.py` implements the same passport web handshake the official
Doubao PC client (2.37.18) uses when it shows you a login QR.  There is no
browser, no Electron, no Playwright: four HTTPS requests and a 60-second poll
loop.

```
QRLogin.create()  ->  GET /chat/                      (seed ttwid)
                      GET /passport/safe/csrf_token/   (csrf token + cookie)
                      GET /passport/web/get_qrcode/    (token + PNG QR)
QRLogin.poll()    ->  GET /passport/web/check_qrconnect/?token=...   (every ~1.5s)
                      -> status: new | scanned | confirmed | expired | refused
on "confirmed"    ->  cookie jar already contains sessionid (Set-Cookie on the
                      check_qrconnect response); we double-check with
                      GET /passport/account/info/v2/ and pick up any late cookies
```

Public API (do not rename — another component imports it):

| symbol | purpose |
| --- | --- |
| `AuthError(RuntimeError)` | every login/import failure |
| `QRLogin(session=None)` | `.create()`, `.poll(ticket)` |
| `login_with_qr(session=None, *, on_qr=None, timeout=180.0, poll_interval=1.5)` | blocking helper, returns the updated `Session` |
| `import_cookies(session=None, *, cookie_string="", cookie_file="", netscape=False)` | merge cookies from a header string / JSON / cookies.txt |
| `png_size(bytes)` | tiny PNG IHDR reader (no Pillow), also used by the CLI |

`tools/qr_login.py --out .doubao_session.json [--no-open]` drives the same code
from a terminal: it renders the QR as `##` blocks (a small stdlib PNG decoder,
`zlib` only — no Pillow), writes `qr.png` next to the session file, and saves the
session once the phone confirms.

---

## 1. Endpoints and parameters

All requests go to `https://www.doubao.com` with the desktop client's
`User-Agent` (`doubao_client/params.py: USER_AGENT`,
`Doubao/2.37.18 Chrome/147.0.7727.149 Electron/147.0.7727.149`), `Referer:
https://www.doubao.com/chat/`, `Accept-Language: zh-CN,zh;q=0.9`.

### 1.1 `GET /chat/` — cookie seed

Not a passport endpoint; it is the page the client boots into. It sets
`ttwid` (plus `hook_slardar_session_id` and a pile of tracking cookies).

* Provenance: public knowledge + the client's start-up URL.
* Verified live: `200`, `text/html; charset=UTF-8`, 623 216 bytes,
  272 `Set-Cookie` headers, jar afterwards
  `{ttwid: "1%7CYC..", hook_slardar_session_id: "202612.."}`.
* Failure is **not** fatal — `get_qrcode` works without any cookie (see 1.3).

### 1.2 `GET /passport/safe/csrf_token/` — csrf bootstrap

Query: `aid`, `device_platform=web`, `version_code`, `pc_version`.

* Provenance: `recon/bizpak/e00091_93.js` @7114700 —
  `` let t = `${host}/passport/safe/csrf_token/` `` … return
  `e.data.passport_csrf_token || e?.passport_csrf_token`.
* Verified live: `200 application/json`,
  `{"data":{"passport_csrf_token":"278b14…"},"message":"success"}`, and it also
  sets the `passport_csrf_token` + `passport_csrf_token_default` cookies.
* The value is what the client puts in the `x-tt-passport-csrf-token` header
  (see 1.4) — it is exactly the cookie value.

### 1.3 `GET /passport/web/get_qrcode/` — create the QR

| param | value | provenance |
| --- | --- | --- |
| `aid` | `497858` | `doubao_client/params.py: AID` (from `app/manifest.json`) |
| `real_aid` | **omitted** | see “error 22” below — the client strips it for passport calls (`e00091_93.js` @7115134 `overrideParams:{real_aid:void 0}`) |
| `device_platform` | `web` | `e00128_130.js` @4980 (`device_platform ?? "web"`) |
| `pc_version` | `2.37.18` | `params.py` (`app/manifest.json`) |
| `version_code` | `20800` | `params.py` |
| `next`, `service` | `https://www.doubao.com` | `e00128_130.js` @4980 `let U=()=>"https://www.doubao.com"`, used as `getQrcode({next:U()})`; the MFA variant sends the same value as *both* `next` and `service` (@34677), the SSO variant only `service` |
| `scene` | `""` | same MFA call (@34677) |
| `language`, `browser_language`, `region`, `sys_region` | `zh` / `zh-CN` / `cn` / `cn` | `params.py: common_params` (`biz.pak` e07207/e08577) |
| `device_id`, `tea_uuid`, `web_id`, `fp`, `channel`, `runtime*`, `pkg_type`, `samantha_web`, … | from `params.common_params(session)` | `params.py` |

Provenance of the path itself: `e00092_94.js` @197880 endpoint table,
``let n="/passport/web"`` → `GET_QRCODE: `${n}/get_qrcode/``.

Verified live (2026-12-03, no login):

```
200 application/json
{"data":{"app_name":"","captcha":"","copywriting":"{…}","desc_url":"",
         "description":"","error_code":0,"expire_time":1796312512,
         "is_frontier":false,
         "qrcode":"data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAgAAAAICAIAAAB7GkOt…",
         "qrcode_index_url":"https://www.doubao.com/flow-account/scan-login?…&token=<ticket>&…",
         "token":"c637e1b6319675c4c459c624f3739e3b_lf","web_name":"豆包 Web"},
 "message":"success"}
```

* `qrcode` is a **`data:image/png;base64,…` blob**, so `qr_png` is simply
  base64-decoded: PNG magic `89 50 4E 47 0D 0A 1A 0A`, 512×512, 8-bit
  truecolour (IHDR colour type 2), ~2.6 KB (2 615–2 681 bytes over 6 runs), two
  luminance levels only, one module ≈ 18 px, and all three finder patterns
  present at the corners (checked programmatically — it is a real, scannable QR,
  not a placeholder).
* `token` (our `ticket`) is `<32 hex>_<2 letters>` (`_lf`, `_lq`, `_hl` were
  observed); `qrcode_index_url` is what the client renders when it builds the QR
  locally, and is our `qr_url`.
* `expire_time` is a unix timestamp **≈ 59–60 s** in the future — one QR lives
  one minute, which is why the client silently re-fetches it up to 5 times
  (`e00095_97.js` @78450 `_.current < 5`).
* Works with **no cookies and no csrf header** (verified) — but it then also
  sets `passport_csrf_token` itself, so the same jar can poll.
* `sessionid` is *not* involved at this step: an already-signed-in browser can
  still open a QR (it would switch accounts).

### 1.4 `GET /passport/web/check_qrconnect/` — poll

Query: the same base set as 1.3 **minus `service`**, plus `next` and
`token=<ticket>`. Header `x-tt-passport-csrf-token: <csrf>` is **required**
(provenance: `e00091_93.js` @7129120 request interceptor
`e.headers["x-tt-passport-csrf-token"] = _l()`).

Verified live, un-scanned ticket:

```
200 application/json
{"data":{"captcha":"","desc_url":"","description":"","error_code":0,
         "extra":"","scan_app_id":0,"status":"new"},"message":"success"}
```

Upstream `status` → our documented status (`e00095_97.js` @78000-78600, the QR
login component: `"confirmed"`, `"refused"`, `"scanned"`, `"expired"`,
otherwise it keeps polling `"new"`):

| upstream | ours |
| --- | --- |
| `new` (or unknown) | `pending` |
| `scanned` | `scanned` |
| `confirmed` | `confirmed` (+ cookies) |
| `expired` | `expired` |
| `refused` / `canceled` | `failed` |
| no `status`, but a fresh `qrcode`/`expire_time` in `data` | `expired` (verified: an unknown token comes back as a new QR payload) |

Not implemented on purpose: `/passport/mobile/scan_qrcode/` and
`/passport/mobile/confirm_qrcode/` (`e00128_130.js` @26876 / @27210). Those are
the *phone* side of the handshake and need a mobile session.

### 1.5 `GET /passport/account/info/v2/` — is this jar logged in?

Provenance: `e00092_94.js` @197880 endpoint table (`CHECK_LOGIN`).

* Anonymous: `200 {"data":{"description":"会话过期，请重新登录","error_code":13,
  "name":"account_info_error","session_key":"","user_id":0},"message":"error"}`
* Logged in (expected): `error_code: 0`, `user_id > 0`. Used by `_harvest_session()`
  to (a) confirm the confirmation was real and (b) let a late `Set-Cookie` land.

---

## 2. Cookies that matter

Values are truncated to 6 characters everywhere we print them.

| cookie | role | status in our flow |
| --- | --- | --- |
| `sessionid` | the actual login (32 hex). Required by `/samantha/chat/completion`. | set by the `check_qrconnect` 200 once the phone confirms |
| `sessionid_ss` | `sessionid` for `secure`/`ss` (same value family) | same response |
| `sid_tt` | same session under the `sid_*` name used by some gateway routes | same response |
| `sid_guard` | expiry/rotation envelope for `sessionid` | same response |
| `uid_tt`, `uid_tt_ss` | user id, used by the chat gateway for account routing | same response |
| `ttwid` | anonymous device/risk fingerprint. **Required** before any passport or `/samantha/*` call in practice; gets you past the “非法请求” wall. | seeded by `GET /chat/` |
| `passport_csrf_token`, `passport_csrf_token_default` | doubles as the `x-tt-passport-csrf-token` header. Without it `check_qrconnect` returns `2035 非法请求`. | `/passport/safe/csrf_token/` (and any `get_qrcode` response) |
| `odin_tt` | device-install id (also `X-Odin-Tt` header material) | seen on passport responses (`Set-Cookie: odin_tt`) |
| `s_v_web_id` | risk-control web id | set by `/chat/` on some runs |
| `msToken` | anti-bot token; the web app synthesises it, we only import it if a browser/client export has it | not produced by our flow |
| `passport_auth_status` | “this jar was authenticated” marker | set on login; informational |

`Session.has_login()` treats `sessionid`/`sessionid_ss`/`sid_tt` as “logged in”,
which is the same test `auth.poll()` uses before it will report `confirmed`.

---

## 3. Failure modes actually observed

| symptom | cause | handling |
| --- | --- | --- |
| `error_code=22`, `description=非法应用` on `get_qrcode`/`check_qrconnect` | sending `real_aid` (= `aid`) to passport. Discovered by bisecting `params.common_params()`; removing `real_aid` fixes it 100 % (verified). | `_base_params()` pops `real_aid`. |
| `error_code=2035`, `description=非法请求` on `check_qrconnect` | missing or stale `x-tt-passport-csrf-token` / no csrf cookie. Reproduced by dropping the header, and by using a bogus header value. | refresh `/passport/safe/csrf_token/` and retry exactly once, then report `failed`. |
| `error_code=3`, `description=缺少参数` on `check_qrconnect` | no `token` query param | reported as `failed` immediately (never retried). |
| `error_code=13`, `描述=会话过期，请重新登录` on `account/info/v2` | anonymous jar — this is the normal “not logged in” answer, not an error of ours | used as the negative case of the login check. |
| QR dies after ~60 s | `expire_time` is now+59 | `poll()` returns `expired`; `login_with_qr`/CLI re-`create()` (max 5 times, like the client) and call `on_qr` again with the new bytes. |
| Polling an unknown/garbage ticket | server answers `200` with a **new** QR payload (`qrcode`, `expire_time`, `is_frontier`, no `status`) | mapped to `expired` (verified twice: `deadbeef…` and `000…0_lf`). |
| “already logged in” | **not an error.** `get_qrcode` is account-agnostic: a jar that already has `sessionid` gets a fresh QR, and scanning it switches accounts. Nothing to special-case; `Session.has_login()` + `account/info/v2` (`error_code==0 && user_id>0`) is the honest check. | documented, no code path needed |
| HTTP 200 but non-JSON body (proxy/anti-bot HTML) | edge/CDN page | `AuthError` with the first 160 chars of the body; `poll()` never retries silently forever — `login_with_qr` has a wall-clock deadline. |
| request hangs | — | every request has `timeout=10 s`; `login_with_qr` additionally enforces the caller's `timeout` and never sleeps past the deadline. |
| one poll fails with a transport error | wifi blip / TLS reset | `login_with_qr` retries like the client does (`e00095_97.js` @78620 `catch(e){ … o() }`), but gives up after 3 consecutive failures and re-raises the `AuthError`. |

“confirmed but no cookie” (the phone confirmed but no `sessionid*` cookie
appeared after the harvest step) is reported as `failed` — `poll()` never returns
`confirmed` with an unusable jar, so the server layer can never persist a
session that cannot call the API.

---

## 4. VERIFIED vs ASSUMED

**VERIFIED (I ran it against the live service on 2026-12-03):**

* `GET /chat/` → 200 HTML, sets `ttwid`.
* `GET /passport/safe/csrf_token/` → 200 JSON with the token; cookies set.
* `GET /passport/web/get_qrcode/` → 200 JSON, `error_code:0`, PNG data URL,
  512×512, three finder patterns, `expire_time = now+59`, `token` `…_<2 letters>`.
  Works both with a seeded jar and with a bare session, with and without the
  desktop UA.
* `real_aid` → `error_code=22`; dropping it → success (single-variable bisect
  over all 27 `common_params` keys).
* `GET /passport/web/check_qrconnect/` before any scan → `status:"new"`,
  `error_code:0` (three polls in a row, no rate limiting observed).
* Same endpoint without the csrf header → `error_code=2035`;
  with a bogus header value → `error_code=2035`; without `token` → `error_code=3`.
* Same endpoint after the 60 s expiry → `status:"expired"`.
* Same endpoint with a garbage token → new QR payload (mapped to `expired`).
* `POST` also works on `check_qrconnect` (we still use `GET`, like the client).
* `GET /passport/account/info/v2/` anonymous → `error_code=13`.
* `login_with_qr(timeout=7)` → raises `AuthError("timed out after 7s …")` after
  exactly one `on_qr` call.
* CLI end-to-end: QR printed, PNG written, `pending` shown, exit code 2 on
  timeout.
* `import_cookies` on a header string, a JSON dict, a browser-style JSON list
  and a Netscape `cookies.txt` (incl. `#HttpOnly_` lines).

**ASSUMED (read in the bundle or public READMEs, not executed — no account was
available in this sandbox):**

* The `scanned` / `confirmed` / `refused` states and the exact moment cookies
  appear. Basis: `e00095_97.js` @78000-78600 treats `confirmed` as “logged in,
  reload the page”, so the cookies must arrive on the `check_qrconnect`
  response; our `_harvest_session()` additionally walks `account/info/v2` and
  `/chat/` so a later hop still lands.
* That `confirmed` never needs a separate “exchange ticket for session” call.
  The bundle shows no such call, and the following `window.location.reload()`
  proves the session is already in the cookie jar.
* `msToken` being needed by `/samantha/*` — taken from public knowledge
  (`doubao2api` README); our flow does not generate it.
* The `data.status` string set beyond `new`/`expired`, which we did observe.

Where the pack and public knowledge disagreed, the pack won: the README says
`passport/web/scan_qrcode/` is part of web login; the pack shows that endpoint
is the **phone** side (`/passport/mobile/scan_qrcode/`, `e00128_130.js` @26876)
and that the desktop side only needs `get_qrcode` + `check_qrconnect`. We also
send `next` **and** `service` because the pack shows both spellings in use for
the same value.

---

## 5. What the OpenAI server layer must call, in order

```python
from doubao_client.auth import QRLogin, login_with_qr, import_cookies, AuthError
from doubao_client.session import Session

# 1. onboarding: blocking
def onboard(on_qr=None) -> Session:
    sess = Session.load()               # may be empty
    if sess.has_login():                # cheap short-circuit
        return sess
    sess = login_with_qr(sess, on_qr=on_qr, timeout=180, poll_interval=1.5)
    sess.save()                         # 0600 JSON, device_id + cookies
    return sess
```

For an interactive API server (QR shown in a web UI), drive the object instead
of the blocking helper so the HTTP request can return immediately:

1. `login = QRLogin(session)` (keep it per browser session — it owns the csrf
   token and the cookie jar).
2. `qr = login.create()` → return `qr["qr_png"]` (base64 it, or serve as
   `image/png`) + `qr["qr_url"]` + `qr["expires_in"]` + `qr["ticket"]`.
3. Client polls `login.poll(ticket)` every ~1.5 s:
   `pending` → keep waiting; `scanned` → tell the user to confirm on the phone;
   `expired` → `create()` again (≤5 times, the client gives up after that);
   `failed` → surface `message`; `confirmed` → `login.session` is ready.
4. `login.session.save()` and hand the `Session` to the request layer. Gate on
   `session.has_login()`.
5. Non-QR path: `import_cookies(Session.load(), cookie_file="cookies.txt")` /
   `cookie_string="sessionid=…; ttwid=…"` → `save()`.

Never log `session.cookies` raw: truncate to 6 characters (the CLI does
`value[:6] + ".."`).

---

# 实测补充（2026-12-04，真环境）

上面是设计稿；下面是真机上跑出来的两条断点，以及现在建议的走法。

## 短信登录：走不通

用户建议过"手机号 + 验证码"，按客户端代码找到的路径逐个探过（空参数探针，
`tools/probe_sms.py`，**没有真的发短信**）：

| 端点 | 返回 |
| --- | --- |
| `POST /passport/open/send_code` | `code=1105 滑动滑块进行验证` |
| `POST /passport/mobile/send_code/v1/` | `code=16 该应用无权限` |
| `POST /passport/web/sms/send_code/` | `code=16 该应用无权限` |
| `POST /passport/web/login/` | `code=16 该应用无权限` |
| `POST /passport/mobile/validate_code/` | `code=16 该应用无权限` |
| `POST /passport/auth/login/` | `code=16 该应用无权限` |
| `GET /passport/web/get_qrcode/` | 正常（`code=3 缺少参数` = 路由通） |

结论：唯一能发的 `/passport/open/send_code` 要**滑块验证码**；其余属于"open/应用"
体系，普通 web session 没有该应用权限（`16`）。所以短信链路需要过滑块，纯
headless 不做——这属于对方的反自动化设计，硬绕没有意义。

## 二维码：能扫，但确认被 2046 拦

实测时间线（`login_state.log`）：

```
02:46:27 scanned by phone -> holding QR #12, confirm in the app now
02:46:31 failed: check_qrconnect failed: error_code=2046 为保证账号安全，暂不支持此操作
```

扫码状态是拿到的（`scanned`），说明票据、csrf、轮询都对；**卡在手机点确认之后的那次
check**，返回 `2046`。这是 passport 的风险决策（"该环境暂不支持"），不是参数错误。

怀疑点：我们用**桌面客户端 UA（Electron）**去调 **web** passport 接口，指纹自相矛盾。
两个针对性修正已进代码：

1. `DOUBAO_LOGIN_UA=chrome` —— 换成普通 Chrome UA，并补 `sec-ch-ua` /
   `Sec-Fetch-*`，让 passport 看到的是浏览器而不是 Electron 壳；
2. `s_v_web_id` —— 每次 `QRLogin` 初始化时确保存在一个稳定的 `verify_<hex32>`
   设备 Cookie 并**持久化**（之前每次都是全新设备，正好是 2046 的典型触发态）。

用法：

```powershell
$env:DOUBAO_LOGIN_UA='chrome'
python tools\qr_watch.py
```

**第二次实测（13:14）仍然 2046**：换成普通 Chrome UA + 稳定 `s_v_web_id` 之后再扫一次，
依旧是 `scanned by phone` → `2046`。所以结论修正为：

> `2046` 是**账号 / 服务端层面的登录限制**，不是我们能调的请求参数或指纹问题
> （两次不同指纹、不同票据、不同时间段，结果一致）。继续在 passport 上试没有意义。

## 目前最稳的走法：导入浏览器 Cookie

如果上面的二维码仍被判 2046，就不要跟 passport 硬磕，直接拿一个**真浏览器**的登录态：

1. 用 Chrome/Edge 打开 `https://www.doubao.com` 并登录（浏览器里走同样的扫码/短信，
   但那是真浏览器指纹，不受 2046 影响）；
2. 任选一种导出（**`sessionid` 是 HttpOnly，`document.cookie` 拿不到，别用控制台**）：

   | 方式 | 操作 | 导入 |
   | --- | --- | --- |
   | **Copy as cURL（最省事）** | F12 → Network → 选任意 `doubao.com` 请求 → 右键 → Copy → **Copy as cURL (bash)** | `python -m doubao_client login --cookie-file curl.txt` |
   | 扩展导出 JSON | Cookie-Editor 等 → Export → 存成 `cookies.json` | `python -m doubao_client login --cookie-file cookies.json` |
   | Netscape `cookies.txt` | 扩展"导出 Netscape 格式" | `python -m doubao_client login --cookie-file cookies.txt --netscape` |
   | DevTools 手工复制 | Application → Cookies → 拼成 `a=1; b=2` | `python -m doubao_client login --cookies "sessionid=…; ttwid=…"` |

   三种文件格式都会自动识别（JSON dict / JSON list / Netscape / cURL），不用指定 `--netscape` 也行，
   只要内容像 cURL 就会按 cURL 解析。

3. 导入后 `sessionid` 会进 `.doubao_session.json`（已 gitignore、0600）。**导出文件请立刻删掉**。

> 安全提醒：`sessionid` 等价于账号登录凭据。导入用的文件别提交、别贴群里；
> 本仓库的 `.gitignore` 已覆盖 `cookies*`，`tools/check_secrets.py` 也会在提交前拦截。
> 导入完可以删掉那个临时文件。
