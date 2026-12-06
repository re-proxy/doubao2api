"""Build the login page with a searchable country selector.

Design notes (matching how the client and mainstream sites do it):
  * a country selector sits to the LEFT of the number field, showing "+86" and a
    caret, so the field itself only holds the local number;
  * the list is searchable by pinyin, English or Chinese;
  * the last choice is remembered (localStorage), defaulting to +86;
  * the number is validated against the selected country, not assumed to be CN.

`__COUNTRIES__` is replaced with the compact table from `countries.compact()`.
"""

from __future__ import annotations

LOGIN_PAGE = r"""<!doctype html><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>doubao2api · 登录</title>
<style>
 :root{color-scheme:dark;--bg:#0f1115;--card:#171a21;--line:#232833;--line2:#2b3140;
       --fg:#e8e8ea;--dim:#8b93a1;--blue:#3b6ef6;--ok:#3fb950;--err:#ff7b72}
 *{box-sizing:border-box}
 body{font:15px/1.65 system-ui,-apple-system,"Segoe UI",sans-serif;margin:0;
      min-height:100vh;display:grid;place-items:center;background:var(--bg);color:var(--fg)}
 .card{background:var(--card);border:1px solid var(--line);border-radius:14px;
       padding:26px 28px;width:min(440px,92vw);box-shadow:0 10px 40px #0008}
 h1{font-size:17px;margin:0 0 4px;font-weight:600}
 p.hint{margin:0 0 16px;color:var(--dim);font-size:13px}
 label{display:block;font-size:13px;color:#9aa3b2;margin:14px 0 6px}
 .field{display:flex;gap:8px}
 .cc{position:relative;flex:0 0 116px}
 .cc-btn{width:100%;height:44px;display:flex;align-items:center;justify-content:space-between;
         gap:6px;padding:0 11px;border-radius:9px;border:1px solid var(--line2);
         background:#0f1218;color:var(--fg);cursor:pointer;font-size:14px}
 .cc-btn:hover{border-color:#3a4256}
 .cc-btn .dial{font-variant-numeric:tabular-nums}
 .cc-btn .caret{color:var(--dim);font-size:10px}
 .cc-panel{position:absolute;z-index:40;top:50px;left:0;width:300px;max-height:280px;
           display:none;flex-direction:column;background:#141922;
           border:1px solid var(--line2);border-radius:10px;overflow:hidden;
           box-shadow:0 16px 40px #000a}
 .cc-panel.open{display:flex}
 .cc-search{margin:8px;padding:8px 10px;border-radius:8px;border:1px solid var(--line2);
            background:#0f1218;color:var(--fg);font-size:14px;width:calc(100% - 16px)}
 .cc-list{overflow:auto;padding:0 6px 8px}
 .cc-item{display:flex;justify-content:space-between;gap:10px;padding:7px 10px;
          border-radius:7px;cursor:pointer;font-size:13.5px}
 .cc-item:hover,.cc-item.active{background:#1d2635}
 .cc-item .r{color:var(--dim);font-variant-numeric:tabular-nums}
 input.num{flex:1;height:44px;padding:0 13px;border-radius:9px;border:1px solid var(--line2);
           background:#0f1218;color:var(--fg);font-size:15px;letter-spacing:.4px;
           font-variant-numeric:tabular-nums;min-width:0}
 input:focus{outline:2px solid var(--blue);outline-offset:1px;border-color:var(--blue)}
 button.main{margin-top:16px;width:100%;height:44px;border:0;border-radius:9px;
             background:var(--blue);color:#fff;font-size:15px;font-weight:600;cursor:pointer}
 button.main:disabled{background:var(--line2);color:#7c8698;cursor:default}
 button.ghost{margin-top:8px;width:100%;height:38px;background:transparent;
              border:1px solid var(--line2);color:#9aa3b2;border-radius:9px;
              font-size:13.5px;cursor:pointer}
 .step{display:none}.step.on{display:block}
 .fmt{margin:7px 0 0;font-size:12px;color:var(--dim)}
 .fmt b{color:#c9a227}
 #msg{margin-top:14px;font-size:13px;min-height:20px;color:var(--dim);word-break:break-word}
 #msg.err{color:var(--err)}#msg.ok{color:var(--ok)}
 #diag{margin-top:14px;font:11px/1.5 ui-monospace,Consolas,monospace;color:#5d6675;
       white-space:pre-wrap;max-height:150px;overflow:auto;border-top:1px solid var(--line);
       padding-top:10px}
</style>
<div class="card">
  <h1>登录豆包</h1>
  <p class="hint">手机号 + 短信验证码。会话会保存到服务器。</p>

  <div class="step on" id="s1">
    <label for="num">手机号</label>
    <div class="field">
      <div class="cc">
        <button class="cc-btn" id="ccBtn" type="button">
          <span class="dial" id="ccDial">+86</span><span class="caret">▼</span>
        </button>
        <div class="cc-panel" id="ccPanel">
          <input class="cc-search" id="ccSearch" placeholder="搜索国家 / 区号 / 拼音">
          <div class="cc-list" id="ccList"></div>
        </div>
      </div>
      <input class="num" id="num" inputmode="numeric" autocomplete="tel"
             placeholder="手机号">
    </div>
    <p class="fmt">选择国家/区号后，<b>只填本地号码（纯数字）</b>，不用再加区号。</p>
    <button class="main" id="b1">获取验证码</button>
    <button class="ghost" id="bNew">我是新用户（注册流程）</button>
  </div>

  <div class="step" id="s2">
    <label for="code">短信验证码</label>
    <input class="num" id="code" inputmode="numeric" maxlength="8"
           placeholder="收到的验证码" autocomplete="one-time-code" style="width:100%">
    <button class="main" id="b2">登录</button>
    <button class="ghost" id="bBack">改手机号 / 重新发送</button>
  </div>

  <div class="step" id="s3">
    <p class="hint" style="color:var(--ok);margin:0">✅ 登录成功</p>
    <p class="hint" id="done-hint"></p>
  </div>

  <div id="msg"></div>
  <div id="diag"></div>
</div>
<script>
const COUNTRIES = __COUNTRIES__;          // [[iso, dial, cn, en, pinyin], ...]
const KEY = 'doubao_login_country';
const $ = id => document.getElementById(id);
const msg = (t, cls) => { const m=$('msg'); m.textContent=t||''; m.className=cls||''; };
const diag = t => { const d=$('diag'); d.textContent=(d.textContent+t+'\n').slice(-3000); };
const show = id => { document.querySelectorAll('.step').forEach(e=>e.classList.remove('on'));
                     $(id).classList.add('on'); };

let current = null;      // [iso, dial, cn, en, py]
let cooldown = 0;

function label(row){ return row[2] + '  +' + row[1]; }

function setCountry(row, remember){
  current = row;
  $('ccDial').textContent = '+' + row[1];
  $('num').placeholder = row[2] === '中国' ? '11 位手机号' : '本地手机号';
  if(remember !== false){ try{ localStorage.setItem(KEY, row[0]); }catch(e){} }
}

function renderList(filter){
  const q = (filter||'').trim().toLowerCase();
  const list = $('ccList');
  list.innerHTML = '';
  const rows = COUNTRIES.filter(r => {
    if(!q) return true;
    return r[2].includes(q) || r[3].toLowerCase().includes(q)
        || r[1] === q.replace('+','') || (r[4]||'').includes(q);
  });
  for(const r of rows.slice(0, 300)){
    const div = document.createElement('div');
    div.className = 'cc-item' + (r[0] === current[0] ? ' active' : '');
    div.innerHTML = '<span>' + r[2] + ' <span style="color:#6b7280">' + r[3] + '</span></span>'
                  + '<span class="r">+' + r[1] + '</span>';
    div.onclick = () => { setCountry(r); closePanel(); };
    list.appendChild(div);
  }
  if(!rows.length) list.innerHTML = '<div class="cc-item">没有匹配</div>';
}

function openPanel(){ $('ccPanel').classList.add('open'); $('ccSearch').value='';
                       renderList(''); $('ccSearch').focus(); }
function closePanel(){ $('ccPanel').classList.remove('open'); }

$('ccBtn').onclick = () => $('ccPanel').classList.contains('open') ? closePanel() : openPanel();
$('ccSearch').oninput = e => renderList(e.target.value);
$('ccSearch').onkeydown = e => {
  if(e.key === 'Escape'){ closePanel(); }
  if(e.key === 'Enter'){
    const first = $('ccList').querySelector('.cc-item');
    if(first) first.click();
  }
};
document.addEventListener('click', e => {
  if(!$('ccPanel').contains(e.target) && e.target !== $('ccBtn')
     && !$('ccBtn').contains(e.target)) closePanel();
});

async function post(url, body){
  const r = await fetch(url, {method:'POST', headers:{'Content-Type':'application/json'},
                              body: JSON.stringify(body||{})});
  let j; try { j = await r.json(); } catch(e){ j = {ok:false, message:'bad response '+r.status}; }
  return j;
}

async function sendCode(isNew){
  const local = ($('num').value || '').replace(/[^\d]/g, '');
  if(!local){ msg('请填写手机号', 'err'); return; }
  if(cooldown > 0){ msg('请等 ' + cooldown + ' 秒后再试', 'err'); return; }

  $('b1').disabled = true; $('bNew').disabled = true;
  msg('正在请求验证码…');
  const j = await post('/login/start', {
      mobile: local, country_code: current[0], new_account: !!isNew });
  diag(JSON.stringify(j).slice(0, 300));
  if(!j.ok){
    msg(j.message || '发送失败', 'err');
    if(j.hint) diag('hint: ' + j.hint);
    $('b1').disabled = false; $('bNew').disabled = false;
    return;
  }
  msg(j.message || '验证码已发送', 'ok');
  show('s2');
  $('code').focus();

  cooldown = 60;
  $('b1').textContent = '重新获取 (' + cooldown + 's)';
  const t = setInterval(() => {
    cooldown -= 1;
    if(cooldown <= 0){
      clearInterval(t);
      $('b1').disabled = false; $('bNew').disabled = false;
      $('b1').textContent = '获取验证码';
      return;
    }
    $('b1').textContent = '重新获取 (' + cooldown + 's)';
  }, 1000);
}

$('b1').onclick = () => sendCode(false);
$('bNew').onclick = () => sendCode(true);
$('bBack').onclick = () => { show('s1'); msg(''); };

$('b2').onclick = async () => {
  const code = ($('code').value || '').replace(/[^\d]/g, '');
  if(!code){ msg('请输入短信验证码', 'err'); return; }
  $('b2').disabled = true; msg('正在登录…');
  const j = await post('/login/code', {code, country_code: current[0]});
  $('b2').disabled = false;
  diag(JSON.stringify(j).slice(0, 300));
  if(j.ok){
    show('s3');
    $('done-hint').textContent = '已保存 ' + (j.cookies||0) + ' 个 Cookie，可以关闭本页。';
    msg('');
  } else {
    msg(j.message || '登录失败', 'err');
    if(j.hint) diag('hint: ' + j.hint);
  }
};

// restore the remembered country, else mainland China
(function init(){
  let iso = null;
  try { iso = localStorage.getItem(KEY); } catch(e) {}
  let row = COUNTRIES.find(r => r[0] === iso);
  if(!row) row = COUNTRIES.find(r => r[0] === 'CN');
  if(!row) row = COUNTRIES[0];
  setCountry(row, false);
  diag('ready · ' + COUNTRIES.length + ' countries');
})();

$('num').addEventListener('keydown', e => { if(e.key === 'Enter') sendCode(false); });
$('code').addEventListener('keydown', e => { if(e.key === 'Enter') $('b2').click(); });
</script>
"""
