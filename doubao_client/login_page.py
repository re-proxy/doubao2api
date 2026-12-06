LOGIN_PAGE = r"""<!doctype html><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>doubao2api · 登录</title>
<style>
 :root{color-scheme:dark}
 body{font:15px/1.65 system-ui,-apple-system,"Segoe UI",sans-serif;margin:0;min-height:100vh;
      display:grid;place-items:center;background:#0f1115;color:#e8e8ea}
 .card{background:#171a21;border:1px solid #232833;border-radius:14px;padding:26px 28px;
       width:min(430px,92vw);box-shadow:0 10px 40px #0008}
 h1{font-size:17px;margin:0 0 4px;font-weight:600}
 p.hint{margin:0 0 16px;color:#8b93a1;font-size:13px}
 label{display:block;font-size:13px;color:#9aa3b2;margin:14px 0 6px}
 input{width:100%;box-sizing:border-box;padding:11px 13px;border-radius:9px;
       border:1px solid #2b3140;background:#0f1218;color:#e8e8ea;font-size:15px;
       letter-spacing:.5px}
 input:focus{outline:2px solid #3b6ef6;outline-offset:1px;border-color:#3b6ef6}
 button{margin-top:14px;width:100%;padding:11px;border:0;border-radius:9px;
        background:#3b6ef6;color:#fff;font-size:15px;font-weight:600;cursor:pointer}
 button:disabled{background:#2b3140;color:#7c8698;cursor:default}
 button.ghost{background:transparent;border:1px solid #2b3140;color:#9aa3b2;
              font-weight:500;margin-top:8px}
 .step{display:none}.step.on{display:block}
 #msg{margin-top:14px;font-size:13px;min-height:20px;color:#9aa3b2;word-break:break-word}
 #msg.err{color:#ff7b72}#msg.ok{color:#3fb950}
 #diag{margin-top:16px;font:11px/1.5 ui-monospace,Consolas,monospace;color:#5d6675;
       white-space:pre-wrap;max-height:160px;overflow:auto;border-top:1px solid #232833;
       padding-top:10px}
 .fmt{margin:6px 0 0;font-size:12px;color:#7c8698}
 .fmt b{color:#c9a227}
</style>
<div class="card">
  <h1>登录豆包</h1>
  <p class="hint">手机号 + 短信验证码。会话会保存到服务器。</p>

  <div class="step on" id="s1">
    <label for="mobile">手机号</label>
    <input id="mobile" inputmode="numeric" maxlength="11"
           placeholder="11 位数字，如 13812345678" autocomplete="tel">
    <p class="fmt">只填 11 位数字：<b>不要带 +86、空格或横线</b></p>
    <button id="b1">获取验证码</button>
    <button class="ghost" id="bNew">我是新用户（注册流程）</button>
  </div>

  <div class="step" id="s2">
    <label for="code">短信验证码</label>
    <input id="code" inputmode="numeric" maxlength="8"
           placeholder="收到的验证码" autocomplete="one-time-code">
    <button id="b2">登录</button>
    <button class="ghost" id="bBack">改手机号 / 重新发送</button>
  </div>

  <div class="step" id="s3">
    <p class="hint" style="color:#3fb950;margin:0">✅ 登录成功</p>
    <p class="hint" id="done-hint"></p>
  </div>

  <div id="msg"></div>
  <div id="diag"></div>
</div>
<script>
const $ = id => document.getElementById(id);
const msg = (t, cls) => { const m=$('msg'); m.textContent=t||''; m.className=cls||''; };
const diag = t => { const d=$('diag'); d.textContent=(d.textContent+t+'\n').slice(-3000); };
const show = id => { document.querySelectorAll('.step').forEach(e=>e.classList.remove('on'));
                     $(id).classList.add('on'); };

async function post(url, body){
  const r = await fetch(url, {method:'POST', headers:{'Content-Type':'application/json'},
                              body: JSON.stringify(body||{})});
  let j; try { j = await r.json(); } catch(e){ j = {ok:false, message:'bad response '+r.status}; }
  return j;
}

let cooldown = 0;

async function sendCode(isNew){
  const raw = $('mobile').value.trim();
  // accept what people actually type, then keep only the digits
  const mobile = raw.replace(/[^\d]/g, '').replace(/^86(?=\d{11}$)/, '');
  if(mobile !== raw) $('mobile').value = mobile;
  if(!/^\d{11}$/.test(mobile)){
    msg('手机号要 11 位数字（例如 13812345678），不要带 +86 或空格', 'err');
    return;
  }
  if(cooldown > 0){ msg('请等 ' + cooldown + ' 秒后再试', 'err'); return; }

  $('b1').disabled = true; $('bNew').disabled = true;
  msg('正在请求验证码…');
  const j = await post('/login/start', {mobile, new_account: !!isNew});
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
  // 60 秒内不允许重复请求：上游对突发会回 7 访问太频繁
  cooldown = 60;
  const tick = setInterval(() => {
    cooldown -= 1;
    if(cooldown <= 0){
      clearInterval(tick);
      $('b1').disabled = false; $('bNew').disabled = false;
      $('b1').textContent = '获取验证码';
      return;
    }
    $('b1').disabled = true; $('bNew').disabled = true;
    $('b1').textContent = '重新获取 (' + cooldown + 's)';
  }, 1000);
  $('b1').textContent = '重新获取 (' + cooldown + 's)';
}

$('b1').onclick = () => sendCode(false);
$('bNew').onclick = () => sendCode(true);
$('bBack').onclick = () => { show('s1'); msg(''); };

$('b2').onclick = async () => {
  const code = $('code').value.trim();
  if(!/^\d{4,8}$/.test(code)){ msg('请输入短信验证码', 'err'); return; }
  $('b2').disabled = true; msg('正在登录…');
  const j = await post('/login/code', {code});
  $('b2').disabled = false;
  diag(JSON.stringify(j).slice(0, 400));
  if(j.ok){
    show('s3');
    $('done-hint').textContent = '已保存 ' + (j.cookies||0) + ' 个 Cookie，可以关闭本页了。';
    msg('');
  } else {
    msg(j.message || '登录失败', 'err');
    if(j.hint) diag('hint: ' + j.hint);
  }
};

$('mobile').addEventListener('keydown', e => { if(e.key === 'Enter') sendCode(false); });
$('code').addEventListener('keydown', e => { if(e.key === 'Enter') $('b2').click(); });
diag('ready');
</script>
"""
