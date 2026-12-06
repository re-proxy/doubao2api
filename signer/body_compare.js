// What EXACTLY goes on the wire for login.sendCode vs a direct transport.post?
//
// Measured:
//   transport.post('/passport/web/send_code/', {mobile, type:7})  -> body plaintext, 3052
//   login.sendCode({mobile})                                      -> body mix_mode=... , 1003
//
// So the service's MF() output is what the server expects, and my Python oracle is
// producing a body that fails differently. Capture both bodies byte for byte, then
// print the obfuscation decoded so the expected plaintext is known.

const fs = require('fs');
const path = require('path');
const { JSDOM } = require('jsdom');

const ROOT = 'F:/Doubao_sandbox/doubao2api-client';
const CHUNK = 'F:/Doubao_sandbox/recon/bizpak/e00092_94.js';
const CSRF = process.env.DOUBAO_CSRF || '';
const MOBILE = process.env.DOUBAO_MOBILE || '13700000000';

const dom = new JSDOM('<!doctype html><html><body></body></html>', {
  url: 'https://www.doubao.com/chat/',
  runScripts: 'outside-only', pretendToBeVisual: true,
});
const w = dom.window;
w.crypto = w.crypto || {};
if (!w.crypto.getRandomValues) {
  w.crypto.getRandomValues = (a) => {
    for (let i = 0; i < a.length; i++) a[i] = Math.floor(Math.random() * 256);
    return a;
  };
}
if (CSRF) w.document.cookie = 'passport_csrf_token=' + CSRF;
try {
  const canvas = require('@napi-rs/canvas');
  w.HTMLCanvasElement.prototype.getContext = function (t) {
    if (t === '2d') return canvas.createCanvas(300, 150).getContext('2d');
    return { getParameter: () => 'v', getExtension: () => null,
             getSupportedExtensions: () => [],
             getShaderPrecisionFormat: () => ({ precision: 23, rangeMin: 127, rangeMax: 127 }),
             createBuffer: () => ({}), bindBuffer() {}, bufferData() {},
             createProgram: () => ({}), createShader: () => ({}), shaderSource() {},
             compileShader() {}, attachShader() {}, linkProgram() {}, useProgram() {},
             drawArrays() {}, clearColor() {}, clear() {}, enable() {},
             getUniformLocation: () => ({}), getAttribLocation: () => 0, uniform2f() {} };
  };
  w.HTMLCanvasElement.prototype.toDataURL = () => 'data:image/png;base64,iVBORw0KGgo=';
} catch {}
w.XMLHttpRequest = class { open() {} setRequestHeader() {} send() {} abort() {}
  addEventListener() {} getAllResponseHeaders() { return ''; } };
w.fetch = async () => ({ ok: true, status: 200,
  headers: { get: () => 'application/json' },
  json: async () => ({ message: 'success', data: {} }), text: async () => '{}' });

w.eval(fs.readFileSync(path.join(ROOT, 'signer/vendor/webmssdk.js'), 'utf8'));
w.eval(fs.readFileSync(CHUNK, 'utf8'));

const registry = w.rspackChunkapp_flow_desktop_framework || [];
let moduleMap = null;
for (const e of registry) {
  if (Array.isArray(e) && e.length >= 2 && typeof e[1] === 'object') { moduleMap = e[1]; break; }
}
const cache = {};
const req = (id) => {
  if (cache[id]) return cache[id].exports;
  const f = moduleMap[id];
  if (typeof f !== 'function') throw new Error('no module ' + id);
  const m = { exports: {} }; cache[id] = m;
  f(m, m.exports, req); return m.exports;
};
req.d = (exports, a, b) => {
  const def = b || a;
  if (!def || typeof def !== 'object') return;
  const asValue = Boolean(b);
  for (const k of Object.keys(def)) {
    if (Object.prototype.hasOwnProperty.call(exports, k)) continue;
    const g = def[k];
    if (asValue || typeof g !== 'function') {
      Object.defineProperty(exports, k,
        { enumerable: true, value: g, writable: true, configurable: true });
    } else {
      Object.defineProperty(exports, k, { enumerable: true, get: g });
    }
  }
};
req.r = (x) => { Object.defineProperty(x, '__esModule', { value: true }); };
req.n = (m) => { const g = m && m.__esModule ? () => m.default : () => m; g.a = g; return g; };
req.o = (o, k) => Object.prototype.hasOwnProperty.call(o, k);
req.t = (v) => v; req.u = (p) => p; req.e = () => Promise.resolve(req);
req.bind = (fn) => fn; req.g = w;

// show what MF produces, and decode it back
const lO = req('lO');
const mixed = lO.MF({ mobile: MOBILE, type: 7 }, ['mobile', 'type']);
console.log('MF output     :', JSON.stringify(mixed));

function deob(hex) {
  const out = [];
  let i = 0;
  while (i < hex.length) {
    const two = hex.slice(i, i + 2);
    out.push(parseInt(two, 16) ^ 5);
    i += 2;
  }
  return Buffer.from(out).toString('utf8');
}
for (const key of ['mobile', 'type']) {
  if (mixed[key]) console.log('  %s decodes to %s', key, JSON.stringify(deob(mixed[key])));
}

const UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
         + '(KHTML, like Gecko) Chrome/147.0.0.0 Safari/537.36';

const seen = [];
function axiosShim() {
  const reqChain = [];
  const interceptors = { request: { use: (fn) => reqChain.push(fn) },
                         response: { use: () => {} } };
  async function run(cfg) {
    let cur = { headers: {}, ...cfg };
    for (const fn of reqChain) {
      try { const out = await fn(cur); if (out && typeof out === 'object') cur = out; }
      catch {}
    }
    const params = cur.params || {};
    const qs = Object.keys(params)
      .filter((k) => params[k] !== undefined && params[k] !== '')
      .map((k) => encodeURIComponent(k) + '=' + encodeURIComponent(params[k])).join('&');
    const url = 'https://www.doubao.com' + cur.url + (qs ? '?' + qs : '');
    const headers = {};
    for (const [k, v] of Object.entries(cur.headers || {})) {
      if (typeof v === 'string') headers[k] = v;
    }
    headers['User-Agent'] = UA;
    headers['Origin'] = 'https://www.doubao.com';
    headers['Referer'] = 'https://www.doubao.com/chat/';

    const wire = String(cur.data || '');
    seen.push({ url: cur.url, body: wire, params });

    let text = '';
    try {
      const res = await fetch(url, { method: (cur.method || 'post').toUpperCase(),
                                     headers, body: wire });
      text = await res.text();
    } catch (e) { text = 'FETCH_ERR ' + e.message; }
    let parsed = {}; try { parsed = JSON.parse(text); } catch {}
    return { data: parsed, status: 200, headers: {} };
  }
  const instance = {
    interceptors,
    get: (url, cfg) => run({ url, method: 'get', ...(cfg || {}) }),
    post: (url, data, cfg) => run({ url, method: 'post', data, ...(cfg || {}) }),
    request: (cfg) => run(cfg), defaults: { headers: {} },
  };
  const axios = { create: () => instance, defaults: { headers: {} }, interceptors,
                  get: instance.get, post: instance.post, request: instance.request };
  axios.default = axios;
  return axios;
}

const ax = axiosShim();
cache.ZZp = { id: 'ZZp', exports: { A: ax, default: ax, ...ax }, loaded: true };

async function main() {
  const UQ = req('SVJ').A;
  const transport = new UQ({
    aid: 497858, appKey: '2094abfccfaeaffd24c622475fba10',
    host: 'https://www.doubao.com', browserInfo: { useBitReport: false },
    extendedFields: false, generalParams: { device_platform: 'web' },
    enableExternalSecondVerify: false, enableMultiSids: true,
  }).request;
  const callable = (cfg) => transport.post(cfg.url, cfg.data,
                                           cfg.params ? { params: cfg.params } : {});

  const Aggregate = req('e1').A;
  const cfg = { aid: 497858, appKey: '2094abfccfaeaffd24c622475fba10',
                host: 'https://www.doubao.com', originHost: 'https://www.doubao.com',
                browserInfo: { useBitReport: false }, extendedFields: false,
                generalParams: { device_platform: 'web' }, request: callable };
  const agg = new Aggregate(cfg);
  const LoginClass = agg.login.constructor;
  const svc = new LoginClass({ ...cfg, request: callable });

  console.log('\n--- login.sendCode wires ---');
  try { await svc.sendCode({ mobile: MOBILE }); } catch {}
  for (const s of seen.slice(-1)) {
    console.log('  body:', s.body);
    const parts = s.body.split('&');
    for (const p of parts) {
      const [k, v] = p.split('=');
      if (k === 'mobile' || k === 'type') {
        console.log('    %s -> %s (plaintext %s)', k, v.slice(0, 40), JSON.stringify(deob(v)));
      }
    }
  }

  console.log('\n--- direct transport.post wires ---');
  seen.length = 0;
  try { await transport.post('/passport/web/send_code/', { mobile: MOBILE, type: 7 }, {}); } catch {}
  for (const s of seen.slice(-1)) {
    console.log('  body:', s.body);
  }
  process.exit(0);
}

main().catch((e) => { console.log('fatal:', e && e.message); process.exit(1); });
