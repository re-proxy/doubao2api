"""The page the user opens in their own browser to finish a login.

It is served by the Docker-side server, but the login itself happens on
doubao.com in the user's real browser — the same engine the desktop client
embeds (Chromium), so the fingerprint and CORS context are genuine.

Flow inside the page:

  1. read `token` (and optionally `return`) from the query string
  2. open doubao.com in a popup / iframe-free window and let the user log in
  3. after login, read the cookies doubao.com set — impossible from JS directly,
     so we ask the user to paste the cookie string OR use the bookmarklet below
  4. POST {token, cookies, device_id} to /login/collect

Note on step 3: `sessionid` is HttpOnly, so `document.cookie` cannot see it. Two
honest options, both offered by the page:

  a) the browser extension / DevTools path: copy the `Cookie` request header
  b) the small helper bookmarklet, which the user runs while on doubao.com

There is no way around this from plain page JS, and pretending otherwise would be
dishonest.
"""

from __future__ import annotations

LOGIN_BROWSER_PAGE = r"""<!doctype html><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>doubao2api · 浏览器登录</title>
<style>
 :root{color-scheme:dark;--bg:#0f1115;--card:#171a21;--line:#232833;--line2:#2b3140;
       --fg:#e8e8ea;--dim:#8b93a1;--blue:#3b6ef6;--ok:#3fb950;--err:#ff7b72;--warn:#c9a227}
 *{box-sizing:border-box}
 body{font:15px/1.65 system-ui,-apple-system,"Segoe UI",sans-serif;margin:0;
      min-height:100vh;display:grid;place-items:center;background:var(--bg);color:var(--fg)}
 .card{background:var(--card);border:1px solid var(--line);border-radius:14px;
       padding:26px 28px;width:min(640px,94vw);box-shadow:0 10px 40px #0008}
 h1{font-size:17px;margin:0 0 6px;font-weight:600}
 h2{font-size:14px;margin:22px 0 8px;color:#c7cedb;font-weight:600}
 p{margin:8px 0;color:var(--dim);font-size:13.5px}
 .tok{font:12px/1.5 ui-monospace,Consolas,monospace;color:#6b7280;
      word-break:break-all;background:#0f1218;padding:8px 10px;border-radius:7px}
 button{padding:11px 16px;border:0;border-radius:9px;background:var(--blue);
        color:#fff;font-size:14.5px;font-weight:600;cursor:pointer}
 button:disabled{background:var(--line2);color:#7c8698;cursor:default}
 button.ghost{background:transparent;border:1px solid var(--line2);color:#9aa3b2;
              font-weight:500}
 textarea{width:100%;min-height:120px;padding:10px 12px;border-radius:9px;
          border:1px solid var(--line2);background:#0f1218;color:var(--fg);
          font:12px/1.5 ui-monospace,Consolas,monospace;resize:vertical}
 input[type=text]{width:100%;padding:10px 12px;border-radius:9px;
          border:1px solid var(--line2);background:#0f1218;color:var(--fg);
          font:12px/1.5 ui-monospace,Consolas,monospace}
 .row{display:flex;gap:10px;align-items:center;flex-wrap:wrap;margin-top:14px}
 .step{display:none}.step.on{display:block}
 .steps{display:flex;gap:6px;margin:16px 0 4px}
 .dot{flex:1;height:3px;border-radius:2px;background:var(--line2)}
 .dot.on{background:var(--blue)}
 .dot.done{background:var(--ok)}
 #msg{margin-top:14px;font-size:13px;min-height:20px;color:var(--dim);word-break:break-word}
 #msg.err{color:var(--err)}#msg.ok{color:var(--ok)}#msg.warn{color:var(--warn)}
 code{background:#0f1218;padding:1px 5px;border-radius:4px;font-size:12px;color:#c7cedb}
 .tip{border-left:3px solid var(--warn);padding-left:12px;margin:14px 0;color:#c7cedb;
      font-size:13px}
</style>
<div class="card">
  <h1>用浏览器完成登录</h1>
  <p>登录在 <b>你自己的浏览器</b> 里进行（和桌面客户端内嵌的 Chromium 是同一个引擎），
     登录成功后把会话回传给服务器。</p>

  <div class="steps">
    <div class="dot on" id="d1"></div><div class="dot" id="d2"></div>
    <div class="dot" id="d3"></div>
  </div>

  <!-- step 1 -->
  <div class="step on" id="s1">
    <h2>1. 在浏览器里登录豆包</h2>
    <p>点击下面的按钮，会在新标签页打开豆包登录页。用手机号 + 短信验证码登录。</p>
    <div class="row">
      <button id="open">打开豆包登录页</button>
      <button class="ghost" id="next">我已登录，下一步</button>
    </div>
    <p class="tok" id="tokline"></p>
  </div>

  <!-- step 2 -->
  <div class="step" id="s2">
    <h2>2. 复制会话 Cookie</h2>
    <div class="tip">
      <b>为什么需要这一步：</b>豆包的 <code>sessionid</code> 是 HttpOnly，页面的 JS
      读不到它，只能由浏览器自己发出。所以需要你从浏览器里把它取出来——
      两种方式任选，都在下面给了步骤。
    </div>

    <h2 style="font-size:13px">方式 A：从开发者工具复制</h2>
    <p>
      在豆包页签按 <code>F12</code> → <b>Network</b> → 刷新页面 → 点任意一个请求 →
      找到 <b>Request Headers</b> 里的 <code>Cookie:</code> 整行，复制它的值。
    </p>

    <h2 style="font-size:13px">方式 B：在豆包页签运行一行代码</h2>
    <p>
      按 <code>F12</code> → <b>Console</b>，粘贴下面这行并回车，然后复制打印出来的内容：
    </p>
    <p class="tok" id="snippet">document.cookie</p>
    <p style="font-size:12.5px">
      注意：如果 <code>document.cookie</code> 里没有 <code>sessionid</code>
      （HttpOnly 的限制），请用方式 A。
    </p>

    <h2 style="font-size:13px">粘贴到这里</h2>
    <textarea id="cookies" placeholder="ttwid=...; sessionid=...; uid_tt=..."></textarea>
    <div class="row">
      <button id="submit">提交登录</button>
      <button class="ghost" id="back">返回上一步</button>
    </div>
  </div>

  <!-- step 3 -->
  <div class="step" id="s3">
    <h2>✅ 完成</h2>
    <p id="done"></p>
    <p>可以关闭这个页面了。服务器那边会自动检测到登录完成。</p>
  </div>

  <div id="msg"></div>

  <!-- offline transfer: used when this browser cannot reach the server at all -->
  <div id="blobwrap" style="display:none;margin-top:18px;border-top:1px solid var(--line);
                            padding-top:14px">
    <h2 style="font-size:13px;margin-top:0">离线转移（不需要任何连通性）</h2>
    <textarea id="blob" readonly style="min-height:90px"></textarea>
    <p id="blobhint" style="white-space:pre-wrap;font-size:12.5px"></p>
  </div>
</div>
<script>
const $ = id => document.getElementById(id);
const msg = (t, cls) => { const m=$('msg'); m.textContent=t||''; m.className=cls||''; };
const show = (id, n) => {
  document.querySelectorAll('.step').forEach(e => e.classList.remove('on'));
  $(id).classList.add('on');
  for (let i = 1; i <= 3; i++) {
    const d = $('d' + i);
    d.className = 'dot' + (i < n ? ' done' : (i === n ? ' on' : ''));
  }
};

const qs = new URLSearchParams(location.search);
// the server injects the token so the page works even if the URL is truncated
const token = qs.get('token') || '__TOKEN__';
const EXPIRES = __EXPIRES__;
// offline copies are written to disk and opened with file://; there is no server
// to talk to, so skip the POST entirely and go straight to the blob
const OFFLINE = '__OFFLINE__' === 'true';
if (!token) {
  msg('缺少 token。请回到服务器端的登录页面重新发起。', 'err');
  $('open').disabled = true;
  $('next').disabled = true;
}
$('tokline').textContent = 'token: ' + (token ? token.slice(0, 16) + '…' : '(缺失)')
    + ' · 有效期 ' + Math.round(EXPIRES / 60) + ' 分钟';
$('snippet').textContent = 'document.cookie';

$('open').onclick = () => {
  const w = window.open('https://www.doubao.com/chat/', '_blank');
  if (!w) msg('弹出窗口被拦截了，请允许本站的弹窗后重试。', 'err');
};
$('next').onclick = () => { show('s2', 2); msg(''); };
$('back').onclick = () => { show('s1', 1); msg(''); };

$('submit').onclick = async () => {
  const raw = $('cookies').value.trim();
  if (!raw) { msg('请先粘贴 Cookie', 'err'); return; }

  // accept "a=1; b=2", a bare "Cookie:" line, or a whole header block
  let text = raw;
  const line = text.match(/^\s*cookie\s*:\s*(.+)$/im);
  if (line) text = line[1];
  text = text.split('\n').filter(l => l.trim()).pop() || text;
  // take the last k=v pair set (the Cookie value itself)
  const parts = text.split(';').map(s => s.trim()).filter(s => s.includes('='));

  const cookies = {};
  for (const p of parts) {
    const i = p.indexOf('=');
    const k = p.slice(0, i).trim();
    const v = p.slice(i + 1).trim();
    if (k) cookies[k] = v;
  }
  const names = Object.keys(cookies);
  if (!names.length) { msg('没解析出任何 cookie', 'err'); return; }
  // The web build logs in with user_token, not sessionid; accept any real credential.
  if (!(cookies.user_token || cookies.flow_cur_user_sec_id
        || cookies.sessionid || cookies.sessionid_ss)) {
    msg('没有找到登录凭据（user_token / sessionid）—— 这说明你复制的不是登录后的 '
        + 'Cookie，或者缺少 HttpOnly 部分。请用方式 A 从 Request Headers 复制完整的一行。',
        'err');
    return;
  }

  // A blob is the offline path: it needs no connectivity between this browser and
  // the server. base64(JSON) keeps it copy-paste safe.
  const payload = JSON.stringify({
    token, device_id: cookies.passport_web_did || '', cookies,
  });
  const blob = btoa(unescape(encodeURIComponent(payload)));

  $('submit').disabled = true;

  // offline copy: no server exists, so never attempt the request
  if (OFFLINE) {
    msg('离线页面：已生成可复制的文本，见下方。', 'ok');
    offerBlob(blob, names.length);
    $('submit').disabled = false;
    return;
  }

  msg('正在回传到服务器…');
  try {
    const r = await fetch('/login/collect', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: payload,
    });
    const j = await r.json();
    if (j.ok) {
      show('s3', 3);
      $('done').textContent = '已回传 ' + names.length + ' 个 cookie。';
      msg('');
      return;
    }
    msg(j.message || '回传失败', 'err');
    offerBlob(blob, names.length);
  } catch (e) {
    // no route to the server (different device / no tunnel): hand over the blob
    msg('连不上服务器（' + e.message + '）。已改为「离线转移」方式，见下方。', 'warn');
    offerBlob(blob, names.length);
  }
};

function offerBlob(blob, count) {
  $('blobwrap').style.display = 'block';
  $('blob').value = blob;
  $('blobhint').textContent =
    '把上面这一整段（共 ' + blob.length + ' 字符，含 ' + count +
    ' 个 cookie）复制，然后在服务器上运行：\n\n' +
    '  python -m doubao_client login --import-blob "<粘贴>"';
  $('submit').disabled = false;
}
</script>
"""
