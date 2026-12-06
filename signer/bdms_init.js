// Drive bdms properly: give it the real aid and let it fetch a token.
//
// The previous run showed bdms loading and immediately asking for a token with
//     POST https://mssdk.bytedance.com/web/r/token?ms_appid=0
// ms_appid=0 means the aid never reached it — bdms.init({aid, paths, ...}) must be
// called with the app id, otherwise the token is anonymous and useless for signing.
//
// This calls bdms.init with aid 497858 and the passport paths, lets the token call
// go to the real network (via node's fetch, proxied into the window), then signs a
// passport path and prints the headers.

const fs = require('fs');
const path = require('path');
const { JSDOM } = require('jsdom');

const ROOT = 'F:/Doubao_sandbox/doubao2api-client';
const VENDOR = path.join(ROOT, 'signer/vendor');
const AID = 497858;

const dom = new JSDOM('<!doctype html><html><body></body></html>', {
  url: 'https://www.doubao.com/chat/',
  referrer: 'https://www.doubao.com/',
  runScripts: 'outside-only', pretendToBeVisual: true,
});
const w = dom.window;

// jsdom has no canvas; bdms fingerprints with it, so stub just enough
w.HTMLCanvasElement.prototype.getContext = function () {
  return {
    fillRect() {}, fillText() {}, drawImage() {}, getImageData: () => ({ data: [] }),
    putImageData() {}, createImageData: () => ({ data: [] }), measureText: () => ({ width: 0 }),
    beginPath() {}, arc() {}, fill() {}, stroke() {}, moveTo() {}, lineTo() {},
    closePath() {}, rect() {}, save() {}, restore() {}, translate() {}, scale() {},
    rotate() {}, clearRect() {}, createLinearGradient: () => ({ addColorStop() {} }),
    canvas: this,
  };
};
w.HTMLCanvasElement.prototype.toDataURL = () => 'data:image/png;base64,00';

w.crypto = w.crypto || {};
if (!w.crypto.getRandomValues) {
  w.crypto.getRandomValues = (a) => {
    for (let i = 0; i < a.length; i++) a[i] = Math.floor(Math.random() * 256);
    return a;
  };
}

const log = [];
const requests = [];

// real network for the token endpoint, via node fetch
w.fetch = async (input, init = {}) => {
  const url = String((input && input.url) || input);
  let body = init.body;
  if (typeof body !== 'string' && body != null) body = JSON.stringify(body);
  requests.push({ url, method: init.method || 'GET', body });
  try {
    const res = await fetch(url, {
      method: init.method || 'GET',
      headers: init.headers || {},
      body: (init.method || 'GET').toUpperCase() === 'GET' ? undefined : body,
    });
    const text = await res.text();
    log.push('  fetch ' + url.slice(0, 90) + ' -> ' + res.status + ' (' + text.length + 'B)');
    return {
      ok: res.ok, status: res.status,
      headers: { get: (k) => res.headers.get(k) },
      text: async () => text,
      json: async () => JSON.parse(text),
      clone() { return this; },
    };
  } catch (e) {
    log.push('  fetch FAILED ' + url.slice(0, 80) + ': ' + e.message);
    return { ok: false, status: 0, headers: { get: () => null },
             text: async () => '', json: async () => ({}), clone() { return this; } };
  }
};

w.XMLHttpRequest = class {
  constructor() { this.headers = {}; this.readyState = 0; this.status = 0; }
  open(m, u) { this._m = m; this._u = u; this.readyState = 1; }
  setRequestHeader(k, v) { this.headers[k] = v; }
  getAllResponseHeaders() { return 'content-type: application/json\r\n'; }
  getResponseHeader() { return 'application/json'; }
  send(b) {
    requests.push({ url: this._u, method: this._m, body: String(b || '') });
    const self = this;
    fetch(this._u, { method: this._m, headers: this.headers,
                     body: /post/i.test(this._m) ? String(b || '') : undefined })
      .then(async (r) => {
        const text = await r.text();
        self.status = r.status; self.readyState = 4;
        self.response = text; self.responseText = text;
        log.push('  xhr ' + self._u.slice(0, 80) + ' -> ' + r.status + ' (' + text.length + 'B)');
        if (self.onreadystatechange) self.onreadystatechange();
        if (self.onload) self.onload();
      })
      .catch((e) => { log.push('  xhr FAILED: ' + e.message);
        self.status = 0; self.readyState = 4;
        if (self.onreadystatechange) self.onreadystatechange(); });
  }
  abort() {}
  addEventListener() {}
};

for (const f of ['web-webmssdk.es5.js', 'web-sdk-glue.js', 'web-bdms.js']) {
  const p = path.join(VENDOR, f);
  if (!fs.existsSync(p)) { console.log('missing', f); continue; }
  try { w.eval(fs.readFileSync(p, 'utf8')); console.log('loaded', f); }
  catch (e) { console.log('eval failed', f, e.message); }
}

const PATHS = ['/passport/send_activation_code/', '/passport/web/send_code/'];

console.log("\nbdms before init:", w.bdms ? Object.keys(w.bdms) : 'absent');

async function main() {
  if (w.bdms && typeof w.bdms.init === 'function') {
    try {
      const out = w.bdms.init({
        aid: AID,
        paths: PATHS,
        pageId: 1,
        isSDK: true,
        boe: false,
      });
      console.log('bdms.init ->', out === undefined ? 'void' : JSON.stringify(out).slice(0, 200));
    } catch (e) {
      console.log('bdms.init threw:', e && e.message);
    }
  }

  await new Promise((r) => setTimeout(r, 3000));

  console.log('\n=== requests ===');
  for (const r of requests) {
    console.log(' ', (r.method || 'GET'), r.url.slice(0, 110));
    if (r.body) console.log('     body:', r.body.slice(0, 200));
  }
  console.log('\n=== log ===');
  for (const l of log) console.log(l);

  console.log('\nbdms after init:', w.bdms ? Object.keys(w.bdms) : 'absent');
  // look for a signer anywhere
  for (const holder of ['bdms', 'byted_acrawler', 'secsdk']) {
    const obj = w[holder];
    if (!obj) continue;
    for (const k of Object.keys(obj)) {
      if (/sign|token|frontier/i.test(k)) {
        console.log(`  ${holder}.${k}: ${typeof obj[k]}`);
      }
    }
  }
}

main().catch((e) => console.log('fatal:', e && e.message));
