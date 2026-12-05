"""OpenAI-compatible HTTP surface (stdlib only: no FastAPI, no browser).

Endpoints
    GET  /health
    GET  /auth/status
    GET  /v1/models
    POST /v1/chat/completions        (stream + non-stream)

Auth: set DOUBAO_API_KEY to require `Authorization: Bearer <key>`.
`DOUBAO_API_KEY=any` accepts any non-empty token.
"""

from __future__ import annotations

import json
import os
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Iterator
from urllib.parse import unquote as urllib_parse_unquote

from . import im_protocol as im
from .client import DoubaoClient, DoubaoError, NotLoggedIn, RiskControl
from .session import Session

MODELS = {
    "doubao": {"need_deep_think": 0, "label": "quick"},
    "doubao-pro": {"need_deep_think": 0, "label": "quick (alias)"},
    "doubao-think": {"need_deep_think": 1, "label": "think (reasoning trace)"},
    "doubao-expert": {"need_deep_think": 3, "label": "expert (deep reasoning)"},
}

API_KEY = os.environ.get("DOUBAO_API_KEY", "")
STATE: dict[str, Any] = {"client": None, "started": time.time(), "requests": 0, "lock": threading.Lock()}

# Conversation memory. The upstream does NOT remember turns for us (verified:
# a continuation carrying only conversation_id answers as if new), so the server
# keeps the transcript per conversation_id and replays it on each request.
CONVERSATIONS: dict[str, list[tuple[str, str]]] = {}
CONV_MAX_TURNS = int(os.environ.get("DOUBAO_CONV_MAX_TURNS", "20"))
CONV_LOCK = threading.Lock()


def remember(conversation_id: str, role: str, text: str) -> None:
    if not conversation_id or not text:
        return
    with CONV_LOCK:
        turns = CONVERSATIONS.setdefault(conversation_id, [])
        turns.append((role, text))
        if len(turns) > CONV_MAX_TURNS * 2:
            del turns[: len(turns) - CONV_MAX_TURNS * 2]


def history_for(conversation_id: str) -> list[tuple[str, str]]:
    if not conversation_id:
        return []
    with CONV_LOCK:
        return list(CONVERSATIONS.get(conversation_id, []))

# QR login park: one in-flight ticket at a time, refreshed on expiry.
QR_STATE: dict[str, Any] = {"login": None, "ticket": "", "png": b"", "expires": 0.0,
                            "lock": threading.Lock()}

# Phone+SMS login (slider solved by the human, in their own browser).
LOGIN_STATE: dict[str, Any] = {"flow": None, "lock": threading.Lock()}


def get_login_flow() -> Any:
    from .login_flow import LoginFlow

    with LOGIN_STATE["lock"]:
        flow = LOGIN_STATE.get("flow")
        if flow is None:
            flow = LoginFlow(get_client().session)
            LOGIN_STATE["flow"] = flow
        return flow


def _new_qr_login(session: Session | None = None) -> Any:
    from .auth import QRLogin

    return QRLogin(session)


LOGIN_PAGE = r"""<!doctype html><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>doubao2api-client · 登录</title>
<style>
 :root{color-scheme:dark}
 body{font:15px/1.65 system-ui,-apple-system,"Segoe UI",sans-serif;margin:0;min-height:100vh;
      display:grid;place-items:center;background:#0f1115;color:#e8e8ea}
 .card{background:#171a21;border:1px solid #232833;border-radius:14px;padding:26px 28px;
       width:min(430px,92vw);box-shadow:0 10px 40px #0008}
 h1{font-size:17px;margin:0 0 4px;font-weight:600}
 p.hint{margin:0 0 18px;color:#8b93a1;font-size:13px}
 label{display:block;font-size:13px;color:#9aa3b2;margin:12px 0 6px}
 input{width:100%;box-sizing:border-box;padding:11px 13px;border-radius:9px;border:1px solid #2b3140;
       background:#0f1218;color:#e8e8ea;font-size:15px;letter-spacing:.5px}
 input:focus{outline:2px solid #3b6ef6;outline-offset:1px;border-color:#3b6ef6}
 button{margin-top:14px;width:100%;padding:11px;border:0;border-radius:9px;background:#3b6ef6;
        color:#fff;font-size:15px;font-weight:600;cursor:pointer}
 button:disabled{background:#2b3140;color:#7c8698;cursor:default}
 .step{display:none}.step.on{display:block}
 #capwrap{margin-top:14px;min-height:60px}
 #msg{margin-top:14px;font-size:13px;min-height:20px;color:#9aa3b2;word-break:break-all}
 #msg.err{color:#ff7b72}
 #diag{margin-top:16px;font:11px/1.5 ui-monospace,Consolas,monospace;color:#5d6675;
       white-space:pre-wrap;max-height:150px;overflow:auto;border-top:1px solid #232833;padding-top:10px}
</style>
<div class="card">
  <h1>登录豆包</h1>
  <p class="hint">手机号 + 短信验证码。需要滑块时在下面直接拖，会话会存到服务器上。</p>

  <div class="step on" id="s1">
    <label for="mobile">手机号</label>
    <input id="mobile" inputmode="numeric" maxlength="11" placeholder="11 位手机号" autocomplete="tel">
    <button id="b1">获取验证码</button>
  </div>

  <div class="step" id="s2">
    <div id="capwrap"></div>
    <div class="step" id="s2b">
      <label for="code">短信验证码</label>
      <input id="code" inputmode="numeric" maxlength="6" placeholder="6 位数字" autocomplete="one-time-code">
      <button id="b2">登录</button>
    </div>
  </div>

  <div class="step" id="s3">
    <p class="hint" style="color:#3fb950;margin:0">✅ 登录成功，会话已保存到服务器。</p>
    <p class="hint" id="done-hint"></p>
  </div>

  <div id="msg"></div>
  <div id="diag"></div>
</div>
<script>
const $ = id => document.getElementById(id);
const msg = (t, bad) => { const m=$('msg'); m.textContent=t||''; m.className = bad?'err':''; };
const diag = t => { const d=$('diag'); d.textContent = (d.textContent + t + '\n').slice(-4000); };
const show = id => { document.querySelectorAll('.step').forEach(e=>e.classList.remove('on')); $(id).classList.add('on'); };

async function post(url, body){
  const r = await fetch(url, {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body||{})});
  let j; try { j = await r.json(); } catch(e){ j = {ok:false, message:'bad response '+r.status}; }
  if(!r.ok) j.ok = false;
  return j;
}

let confTried = false;

function loadSdk(cb){
  // Only the SDK's own marker counts. Checking window.renderCaptcha was a bug:
  // this page defines a function of that name, so the check passed before the
  // script had loaded and we ended up calling ourselves (infinite recursion).
  if (window.initVerifyCenter) return cb(true);
  const s = document.createElement('script');
  s.src = $('captchaCdn').value;
  s.onload = () => { diag('captcha.js loaded'); cb(true); };
  s.onerror = () => { diag('captcha.js FAILED to load'); cb(false); };
  document.head.appendChild(s);
}

// Named differently from the vendor global on purpose: a top-level
// `function renderCaptcha` would shadow window.renderCaptcha.
function renderVerifyWidget(conf){
  if (confTried) { diag('render already attempted; not retrying'); return false; }
  confTried = true;
  let data = null;
  try { data = typeof conf === 'string' ? JSON.parse(conf) : conf; } catch(e) { diag('conf is not json: '+e.message); }
  // aid must be an int and must live inside commonOptions: the SDK reads
  // `options.commonOptions.aid` and rejects the render otherwise
  // ("The parameter aid is required and of type int").
  const AID = Number((data && data.aid) || 497858) || 497858;
  const options = {
    aid: AID,
    commonOptions: { aid: AID, region: 'cn', language: 'zh' },
    captchaOptions: { aid: AID },
    verify_data: conf, verifyData: data, region: 'cn', language: 'zh',
  };
  const success = res => {
    diag('successCb: ' + JSON.stringify(res).slice(0,400));
    let ticket = '';
    try {
      if (typeof res === 'string') ticket = res;
      else if (res) ticket = res.verify_ticket || res.ticket || res.verifyTicket
                    || (res.data && (res.data.verify_ticket || res.data.ticket)) || '';
    } catch(e) {}
    // The callback only says "verified"; the ticket to send back is the one the
    // challenge handed out (verify_center_decision_conf.verify_ticket).
    if (!ticket && data && data.verify_ticket) {
      ticket = data.verify_ticket;
      diag('no ticket in callback -> using the challenge ticket');
      // Enumerate everything that could still be holding the real ticket, so one
      // more round settles it instead of guessing again.
      try {
        const vc2 = window.__vc;
        if (vc2) {
          for (const holder of ['myVerify', 'myOptions']) {
            const o = vc2[holder];
            if (!o) continue;
            diag(holder + ' keys: ' + Object.keys(o).join(','));
            for (const k of Object.keys(o)) {
              try {
                const v = o[k];
                if (typeof v === 'function') {
                  const r = v.call(o);
                  if (typeof r === 'string' && r.length > 8) diag(holder + '.' + k + '() -> ' + r.slice(0, 60));
                } else if (typeof v === 'string' && /VTIDEF|verify/i.test(v)) {
                  diag(holder + '.' + k + ' = ' + v.slice(0, 60));
                }
              } catch(e) {}
            }
          }
        }
      } catch(e) { diag('enumerate failed: ' + e.message); }
    }
    if (!ticket) { try { ticket = window.getCaptchaWebId && '' || ''; } catch(e) {} }
    if (ticket) submitTicket(ticket);
    else msg('滑块通过但没拿到 ticket，看下面的诊断', true);
  };
  const closeCb = () => diag('closeCb fired');
  const payload = { captchaOptions: { successCb: success, closeCb: closeCb }, successCb: success, closeCb: closeCb };
  const box = $('capwrap');
  // The widget mounts into a container; different builds read it from different
  // keys, so offer all of the plausible ones.
  const withBox = Object.assign({}, payload, options, {
    container: box, el: box, element: box, mountNode: box,
    captchaOptions: Object.assign({}, options.captchaOptions, payload.captchaOptions,
                                  { container: box, el: box, element: box, mountNode: box }),
  });
  diag('capwrap before render: ' + box.childElementCount + ' children');

  diag('globals: ' + ['initVerifyCenter','initVerifyOptions','renderCaptcha','verifySDK','SMS','autoRender','closeCaptcha','getCaptchaWebId']
        .filter(k => typeof window[k] !== 'undefined').join(',') || 'none');
  if (window.verifySDK) diag('verifySDK keys: ' + Object.keys(window.verifySDK).join(','));
  if (window.renderCaptcha) diag('renderCaptcha source: ' + String(window.renderCaptcha).slice(0, 260).replace(/\s+/g,' '));
  diag('script src: ' + $('captchaCdn').value);
  diag('scripts on page: ' + [...document.scripts].map(s=>s.src||'(inline)').join(' | ').slice(0,300));

  let vc = null;
  try {
    if (window.initVerifyCenter) vc = window.initVerifyCenter(options);
    if (vc) { window.__vc = vc; diag('initVerifyCenter -> ' + (typeof vc) + ' keys: ' + Object.keys(vc || {}).join(',')); }
  } catch(e) { diag('initVerifyCenter threw: ' + e.message); }

  const tryCall = (label, fn) => {
    try {
      const r = fn();
      if (r && typeof r.then === 'function') {
        // renderCaptcha is async: a sync try/catch cannot see its failure, and
        // an unhandled rejection just looks like "nothing happened".
        diag(label + ' -> promise');
        r.then(v => diag(label + ' resolved: ' + JSON.stringify(v || null).slice(0, 240)),
               e => diag(label + ' REJECTED: ' + (e && (e.message || e.stack || e))))
         .then(() => setTimeout(reportDom, 600));
        return true;
      }
      diag(label + ' ok'); return true;
    } catch(e) { diag(label + ' threw: ' + e.message); return false; }
  };
  // order matters: renderCaptcha is the documented entry; render/myVerify are fallbacks
  if (vc && typeof vc.renderCaptcha === 'function' && tryCall('vc.renderCaptcha', () => vc.renderCaptcha(withBox))) return true;
  if (vc && vc.myVerify && typeof vc.myVerify.renderCaptcha === 'function'
      && tryCall('vc.myVerify.renderCaptcha', () => vc.myVerify.renderCaptcha(withBox))) return true;
  if (vc && typeof vc.render === 'function' && tryCall('vc.render', () => vc.render(withBox))) { return true; }
  if (vc && typeof vc.init === 'function' && tryCall('vc.init', () => vc.init(withBox))) { return true; }
  if (window.renderCaptcha && tryCall('window.renderCaptcha',
        () => window.renderCaptcha(Object.assign({}, withBox, options)))) { return true; }
  diag('no usable render entry point');
  return false;
}

// Report where the widget actually landed: in our box, somewhere else in the
// document, or nowhere. This is what tells us which container key it honoured.
function reportDom(){
  setTimeout(() => {
    const box = $('capwrap');
    const all = document.querySelectorAll('iframe, canvas, div[class*="captcha"], div[id*="captcha"]');
    diag('capwrap after render: ' + box.childElementCount + ' children');
    diag('captcha-ish nodes in document: ' + all.length
         + (all.length ? ' first=' + (all[0].tagName + '.' + (all[0].className || all[0].id || '')).slice(0,60) : ''));
    if (!box.childElementCount) msg('滑块容器是空的：组件把界面挂到别处了，看诊断', true);
  }, 800);
}

async function submitTicket(ticket){
  msg('滑块已通过，正在发送短信…');
  const j = await post('/login/verify', {ticket});
  if (j.ok) { msg(j.message || '验证码已发送'); show('s2'); $('s2b').classList.add('on'); }
  else if (j.stage === 'captcha' && j.attempt) { msg(j.message || '滑块未通过，请重试', true); confTried=false; startCaptcha(j.attempt.verify_conf); }
  else msg(j.message || '发送失败', true);
}

function startCaptcha(conf){
  show('s2');
  if (!conf) { msg('上游没有返回滑块参数', true); return; }
  loadSdk(ok => {
    if (!ok) { msg('滑块组件加载失败（检查网络/代理）', true); return; }
    $('capwrap').innerHTML = '';
    const done = renderVerifyWidget(conf);
    if (!done) msg('滑块组件初始化失败，诊断见下', true);
  });
}

$('b1').onclick = async () => {
  const mobile = $('mobile').value.trim();
  if (!/^\d{11}$/.test(mobile)) { msg('请输入 11 位手机号', true); return; }
  $('b1').disabled = true; msg('正在请求验证码…');
  const j = await post('/login/start', {mobile});
  $('b1').disabled = false;
  if (!j.ok) { msg(j.message || '请求失败', true); return; }
  if (j.stage === 'captcha') { msg(j.message || '需要滑块验证'); startCaptcha(j.attempt && j.attempt.verify_conf); }
  else { msg(j.message || '验证码已发送'); show('s2'); $('s2b').classList.add('on'); }
};

$('b2').onclick = async () => {
  const code = $('code').value.trim();
  if (!/^\d{4,8}$/.test(code)) { msg('请输入短信验证码', true); return; }
  $('b2').disabled = true; msg('正在登录…');
  const j = await post('/login/code', {code});
  $('b2').disabled = false;
  if (j.ok) { show('s3'); $('done-hint').textContent = '现在可以关闭本页，回到终端继续。'; }
  else msg(j.message || '登录失败', true);
};

diag('ready');
</script>
<input type="hidden" id="captchaCdn" value="__CDN__">
"""


def get_client() -> DoubaoClient:
    with STATE["lock"]:
        cli = STATE.get("client")
        if cli is None:
            cli = DoubaoClient(Session.load())
            STATE["client"] = cli
        return cli


# --------------------------------------------------------------------------- #
# OpenAI <-> doubao translation
# --------------------------------------------------------------------------- #

def _part_text(part: Any) -> tuple[str, list[str]]:
    if isinstance(part, str):
        return part, []
    if not isinstance(part, dict):
        return "", []
    kind = part.get("type")
    if kind in ("text", "input_text"):
        return str(part.get("text") or ""), []
    if kind == "image_url":
        url = part.get("image_url")
        if isinstance(url, dict):
            url = url.get("url")
        return "", [str(url)] if url else []
    return "", []


def flatten_messages(messages: list[dict[str, Any]]) -> tuple[str, list[str]]:
    """Collapse an OpenAI message list into one prompt + image URLs.

    The doubao endpoint consumes content blocks, not a role-tagged history, so
    multi-turn context is folded into the prompt unless the caller passes a
    ``conversation_id`` (upstream then owns the history).
    """
    system: list[str] = []
    turns: list[str] = []
    images: list[str] = []
    for msg in messages or []:
        role = str(msg.get("role") or "user")
        content = msg.get("content")
        texts: list[str] = []
        if isinstance(content, list):
            for part in content:
                t, imgs = _part_text(part)
                if t:
                    texts.append(t)
                images.extend(imgs)
        elif isinstance(content, str):
            texts.append(content)
        joined = "\n".join(x for x in texts if x).strip()
        if not joined:
            continue
        if role == "system":
            system.append(joined)
        elif role == "assistant":
            turns.append("assistant: %s" % joined)
        else:
            turns.append(joined if not turns else "user: %s" % joined)
    return "\n\n".join(system + turns).strip(), images


def _sse(payload: dict[str, Any]) -> bytes:
    return ("data: " + json.dumps(payload, ensure_ascii=False) + "\n\n").encode("utf-8")


# --------------------------------------------------------------------------- #
# HTTP layer
# --------------------------------------------------------------------------- #

class Handler(BaseHTTPRequestHandler):
    server_version = "doubao2api-client/0.1"
    protocol_version = "HTTP/1.1"

    # -- helpers --------------------------------------------------------- #
    def _json(self, status: int, payload: dict[str, Any]) -> None:
        blob = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(blob)))
        self.end_headers()
        self.wfile.write(blob)

    def _authorized(self) -> bool:
        if not API_KEY:
            return True
        header = self.headers.get("authorization", "")
        token = header[7:].strip() if header.lower().startswith("bearer ") else ""
        if API_KEY == "any":
            return bool(token)
        return token == API_KEY

    def _require_auth(self) -> bool:
        if self._authorized():
            return True
        self._json(401, {"error": {"message": "invalid api key", "type": "auth"}})
        return False

    def log_message(self, fmt: str, *args: Any) -> None:  # quieter, query-free logging
        # Query strings are deliberately dropped: /login/status carries a ticket
        # and other routes can carry user content. Path + status code is enough.
        path = (getattr(self, "path", "") or "").split("?")[0]
        code = args[1] if len(args) > 1 else "-"
        print("[%s] %s %s %s" % (self.log_date_time_string(),
                                 getattr(self, "command", "-"), path, code))

    # -- routes ---------------------------------------------------------- #
    def _authed_or_loopback(self) -> bool:
        """Login endpoints: open on loopback, or with `?key=<api key>` from afar.

        A browser cannot send a bearer header on a plain navigation, so when the
        service runs in a container (browser is not on the same host) the login
        page must be reachable another way. `?key=` carries the same secret in
        the URL; it is only accepted when DOUBAO_API_KEY is actually set.
        """
        if self._authorized():
            return True
        host = (self.client_address or ("",))[0]
        if host in ("127.0.0.1", "::1", "localhost"):
            return True
        if API_KEY and "?" in self.path:
            query = self.path.split("?", 1)[1]
            for part in query.split("&"):
                if part.startswith("key="):
                    from urllib.parse import unquote

                    given = unquote(part[4:])
                    return given == API_KEY or API_KEY == "any" and bool(given)
        return False

    def _qr_image(self) -> None:
        from .auth import AuthError

        with QR_STATE["lock"]:
            login = QR_STATE.get("login")
            fresh = (QR_STATE.get("png") and time.time() < QR_STATE.get("expires", 0) - 3)
            if login is None or not fresh:
                login = _new_qr_login(get_client().session)
                try:
                    qr = login.create()
                except Exception as e:
                    return self._json(502, {"error": {"message": "qr create failed: %s" % e,
                                                      "type": "login_error"}})
                QR_STATE.update({"login": login, "ticket": qr["ticket"], "png": qr["qr_png"],
                                 "expires": time.time() + float(qr.get("expires_in") or 60)})
            png = QR_STATE["png"]
        self.send_response(200)
        self.send_header("Content-Type", "image/png")
        self.send_header("Content-Length", str(len(png)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(png)

    def _qr_status(self, query: str) -> None:
        from .auth import AuthError

        q = {}
        for part in (query or "").split("&"):
            if "=" in part:
                k, v = part.split("=", 1)
                q[k] = urllib_parse_unquote(v)
        ticket = q.get("ticket") or ""

        with QR_STATE["lock"]:
            login = QR_STATE.get("login")
            current = QR_STATE.get("ticket") or ""
            if ticket and current and ticket != current:
                return self._json(200, {"status": "expired", "message": "二维码已刷新",
                                        "reload": True, "ticket": current})
            if login is None:
                return self._json(200, {"status": "expired", "message": "还没有二维码，正在获取",
                                        "reload": True, "ticket": ""})
            try:
                res = login.poll(current)
            except AuthError as e:
                return self._json(200, {"status": "failed", "message": str(e)[:300],
                                        "ticket": current, "reload": True})
            status = res.get("status", "pending")
            cookies = res.get("cookies") or {}
            if status == "confirmed" and cookies:
                client = get_client()
                client.session.cookies.update(cookies)
                try:
                    client.session.save()
                except Exception:
                    pass
                http = getattr(client, "http", None)
                if http is not None:
                    http.cookies.update(cookies)
                STATE["client"] = client
                QR_STATE.update({"login": None, "ticket": "", "png": b"", "expires": 0.0})
            elif status == "expired":
                QR_STATE.update({"login": None, "ticket": "", "png": b"", "expires": 0.0})
        out = {"status": status, "message": res.get("message", ""), "ticket": current,
               "has_session": bool((res.get("cookies") or {}).get("sessionid"))}
        if status == "expired":
            out["reload"] = True
        self._json(200, out)

    def do_GET(self) -> None:  # noqa: N802
        path = self.path.split("?")[0].rstrip("/") or "/"
        query = self.path.split("?", 1)[1] if "?" in self.path else ""
        if path in ("/login", "/login/qr", "/login/status"):
            if not self._authed_or_loopback():
                return self._json(401, {"error": {"message": "invalid api key", "type": "auth"}})
            if path == "/login":
                from .login_flow import CAPTCHA_CDN

                html = (LOGIN_PAGE.replace("__CDN__", CAPTCHA_CDN)
                        .replace("__T__", str(int(time.time())))).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(html)))
                self.end_headers()
                return self.wfile.write(html)
            if path == "/login/qr":
                return self._qr_image()
            return self._qr_status(query)

        if path == "/health":
            cli = get_client()
            return self._json(200, {
                "status": "ok",
                "logged_in": cli.session.has_login(),
                "sign_mode": cli.sign_mode,
                "device_id": cli.session.device_id,
                "uptime_s": round(time.time() - STATE["started"], 1),
                "requests": STATE["requests"],
            })
        if not self._require_auth():
            return
        if path == "/v1/models":
            return self._json(200, {"object": "list", "data": [
                {"id": mid, "object": "model", "created": 0, "owned_by": "doubao",
                 "description": meta["label"]} for mid, meta in MODELS.items()]})
        if path == "/auth/status":
            return self._json(200, get_client().health())
        self._json(404, {"error": {"message": "not found: %s" % path, "type": "not_found"}})

    def do_POST(self) -> None:  # noqa: N802
        path = self.path.split("?")[0].rstrip("/") or "/"
        if path.startswith("/login/"):
            if not self._authed_or_loopback():
                return self._json(401, {"error": {"message": "invalid api key", "type": "auth"}})
            return self._login_post(path)
        if not self._require_auth():
            return
        if path != "/v1/chat/completions":
            return self._json(404, {"error": {"message": "not found: %s" % path, "type": "not_found"}})
        try:
            length = int(self.headers.get("content-length") or 0)
            body = json.loads(self.rfile.read(length) or b"{}")
        except Exception as e:
            return self._json(400, {"error": {"message": "bad json: %s" % e, "type": "bad_request"}})
        self._chat(body)

    # -- phone + SMS login (slider is solved in the user's browser) --------- #
    def _login_post(self, path: str) -> None:
        from .login_flow import LoginError

        try:
            length = int(self.headers.get("content-length") or 0)
            body = json.loads(self.rfile.read(length) or b"{}")
        except Exception as e:
            return self._json(400, {"ok": False, "message": "bad json: %s" % e})

        flow = get_login_flow()
        try:
            if path == "/login/start":
                result = flow.start(str(body.get("mobile") or ""))
            elif path == "/login/verify":
                result = flow.solve(str(body.get("ticket") or ""))
            elif path == "/login/code":
                result = flow.submit_code(str(body.get("code") or ""))
            else:
                return self._json(404, {"ok": False, "message": "not found: %s" % path})
        except LoginError as e:
            return self._json(200, {"ok": False, "message": str(e)})
        except Exception as e:  # network etc.
            return self._json(200, {"ok": False, "message": "upstream error: %s" % e})

        if result.get("stage") == "done":
            # hand the live session to the API client and persist it
            client = get_client()
            client.session.cookies.update(flow.session.cookies)
            try:
                client.session.save()
            except Exception:
                pass
            http = getattr(client, "http", None)
            if http is not None:
                http.cookies.update(flow.session.cookies)
            STATE["client"] = client
            LOGIN_STATE["flow"] = None
        self._json(200, {"ok": True, **result})

    # -- chat ------------------------------------------------------------ #
    def _chat(self, body: dict[str, Any]) -> None:
        model = str(body.get("model") or "doubao")
        if model not in MODELS:
            return self._json(400, {"error": {"message": "unknown model %r" % model,
                                              "type": "bad_request"}})
        prompt, images = flatten_messages(body.get("messages") or [])
        if not prompt and not images:
            return self._json(400, {"error": {"message": "empty messages", "type": "bad_request"}})
        if images:
            return self._json(400, {"error": {
                "message": "image inputs are not wired yet: upload support lands with /v1/images",
                "type": "not_implemented"}})

        cli = get_client()
        need = MODELS[model]["need_deep_think"]
        cid = "chatcmpl-" + uuid.uuid4().hex[:24]
        created = int(time.time())
        conv = str(body.get("conversation_id") or "")
        bot = str(body.get("bot_id") or "")
        # Replay the stored transcript: the upstream does not recall turns by id.
        history = history_for(conv)
        STATE["requests"] += 1

        if not body.get("stream"):
            try:
                result = cli.chat(prompt, need_deep_think=need, conversation_id=conv,
                                  bot_id=bot, history=history)
            except DoubaoError as e:
                return self._json(503 if isinstance(e, (NotLoggedIn, RiskControl)) else 502,
                                  {"error": e.as_dict()})
            conv_id = result.conversation_id or conv
            remember(conv_id, "user", prompt)
            remember(conv_id, "assistant", result.text)
            message: dict[str, Any] = {"role": "assistant", "content": result.text}
            if result.thinking:
                message["reasoning_content"] = result.thinking
            if conv_id:
                message["conversation_id"] = conv_id
            return self._json(200, {
                "id": cid, "object": "chat.completion", "created": created, "model": model,
                "conversation_id": conv_id,
                "choices": [{"index": 0, "message": message, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
            })

        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("X-Accel-Buffering", "no")
        self.send_header("Connection", "close")
        self.end_headers()

        def chunk(delta: dict[str, Any], finish: str | None = None) -> bytes:
            return _sse({"id": cid, "object": "chat.completion.chunk", "created": created,
                         "model": model,
                         "choices": [{"index": 0, "delta": delta, "finish_reason": finish}]})

        answered = ""
        conv_id = conv
        try:
            self.wfile.write(chunk({"role": "assistant"}))
            stream: Iterator[Any] = cli.chat_stream(prompt, need_deep_think=need,
                                                    conversation_id=conv, bot_id=bot,
                                                    history=history)
            for ev in stream:
                text = getattr(ev, "text", "") or ""
                think = getattr(ev, "thinking", "") or ""
                # A block type other than the text one is reasoning, even when the
                # payload text arrives in the same field.
                blocks = getattr(ev, "block_types", None) or []
                if text and blocks and all(b != im.BLOCK_TEXT for b in blocks):
                    think, text = text, ""
                if getattr(ev, "conversation_id", ""):
                    conv_id = ev.conversation_id
                if think:
                    self.wfile.write(chunk({"reasoning_content": think}))
                if text:
                    answered += text
                    self.wfile.write(chunk({"content": text}))
            self.wfile.write(chunk({}, "stop"))
        except (BrokenPipeError, ConnectionResetError):
            remember(conv_id, "user", prompt)
            remember(conv_id, "assistant", answered)
            return
        except DoubaoError as e:
            self.wfile.write(_sse({"error": e.as_dict()}))
        finally:
            remember(conv_id, "user", prompt)
            remember(conv_id, "assistant", answered)
            try:
                self.wfile.write(b"data: [DONE]\n\n")
                self.wfile.flush()
            except Exception:
                pass


def serve(host: str = "127.0.0.1", port: int = 9090) -> None:
    httpd = ThreadingHTTPServer((host, port), Handler)
    httpd.daemon_threads = True
    print("doubao2api-client listening on http://%s:%d" % (host, port))
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
