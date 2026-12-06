// Construct the desktop login service class directly, giving it our transport.
//
// The aggregate (e1.A) builds sub-services as `new d({...n, originHost})`, and each
// sub-service's constructor ends with `let {request:t} = e; this.request = t`. So the
// class only needs a config carrying a `request` FUNCTION.
//
// We locate the class by walking the aggregate instance's own sub-objects and reading
// their constructors, then instantiate the one that owns sendCode/smsLogin.

const fs = require('fs');
const path = require('path');
const { JSDOM } = require('jsdom');

const ROOT = 'F:/Doubao_sandbox/doubao2api-client';
const CHUNK = 'F:/Doubao_sandbox/recon/bizpak/e00092_94.js';
const MOBILE = process.env.DOUBAO_MOBILE || '13700000000';
const CSRF = process.env.DOUBAO_CSRF || '';
const CODE = process.env.DOUBAO_CODE || '';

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
  w.HTMLCanvasElement.prototype.getContext = function (type) {
    if (type === '2d') return canvas.createCanvas(300, 150).getContext('2d');
    return { getParameter: (p) => 'v' + p, getExtension: () => null,
             getSupportedExtensions: () => [],
             getShaderPrecisionFormat: () => ({ precision: 23, rangeMin: 127, rangeMax: 127 }),
             createBuffer: () => ({}), bindBuffer() {}, bufferData() {},
             createProgram: () => ({}), createShader: () => ({}), shaderSource() {},
             compileShader() {}, attachShader() {}, linkProgram() {}, useProgram() {},
             drawArrays() {}, clearColor() {}, clear() {}, enable() {},
             getUniformLocation: () => ({}), getAttribLocation: () => 0, uniform2f() {} };
  };
  w.HTMLCanvasElement.prototype.toDataURL = () => 'data:image/png;base64,iVBORw0KGgo=';
} catch (e) { console.log('canvas stub:', e.message); }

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

const UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
         + '(KHTML, like Gecko) Chrome/147.0.0.0 Safari/537.36';

function axiosShim() {
  const reqChain = []; const resChain = [];
  const interceptors = { request: { use: (fn) => reqChain.push(fn) },
                         response: { use: (ok) => resChain.push(ok) } };
  async function run(cfg) {
    let cur = { headers: {}, ...cfg };
    for (const fn of reqChain) {
      try { const out = await fn(cur); if (out && typeof out === 'object') cur = out; }
      catch (e) { console.log('  interceptor err:', e && e.message); }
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

    console.log('\n[REQUEST]', (cur.method || 'post').toUpperCase(), cur.url);
    console.log('  body:', String(cur.data || '').slice(0, 240));
    let status = 0, text = '';
    try {
      const res = await fetch(url, { method: (cur.method || 'post').toUpperCase(),
                                     headers, body: String(cur.data || '') });
      status = res.status; text = await res.text();
    } catch (e) { console.log('  fetch failed:', e.message); return { data: {}, status: 0 }; }
    console.log('  [RESPONSE]', status, text.slice(0, 320));
    let parsed = {}; try { parsed = JSON.parse(text); } catch {}
    let response = { data: parsed, status, headers: {} };
    for (const fn of resChain) { try { response = await fn(response); } catch {} }
    return response;
  }
  const instance = {
    interceptors,
    get: (url, cfg) => run({ url, method: 'get', ...(cfg || {}) }),
    post: (url, data, cfg) => run({ url, method: 'post', data, ...(cfg || {}) }),
    put: (url, data, cfg) => run({ url, method: 'put', data, ...(cfg || {}) }),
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

  // a `request` that the sub-services can call
  const callable = (cfg) => transport.post(cfg.url, cfg.data, cfg.params ? { params: cfg.params } : {});

  const Aggregate = req('e1').A;
  const cfg = { aid: 497858, appKey: '2094abfccfaeaffd24c622475fba10',
                host: 'https://www.doubao.com', originHost: 'https://www.doubao.com',
                browserInfo: { useBitReport: false }, extendedFields: false,
                generalParams: { device_platform: 'web' }, request: callable };
  const agg = new Aggregate(cfg);

  // find the class behind a service that has sendCode, then build it ourselves
  const probe = agg.login;
  const LoginClass = probe && probe.constructor;
  console.log('login service class:', LoginClass && LoginClass.name,
              'arity', LoginClass && LoginClass.length);

  let svc = probe;
  if (LoginClass && LoginClass.length >= 1) {
    try {
      svc = new LoginClass({ ...cfg, request: callable });
      console.log('rebuilt login service; sendCode:', typeof svc.sendCode,
                  '| smsLogin:', typeof svc.smsLogin);
    } catch (e) { console.log('rebuild failed:', e.message); }
  }

  if (typeof svc.sendCode === 'function') {
    console.log('\n--- login.sendCode ---');
    try {
      const out = await svc.sendCode({ mobile: MOBILE });
      console.log('resolved:', JSON.stringify(out).slice(0, 240));
    } catch (e) {
      console.log('rejected:', String(e && (e.message || JSON.stringify(e))).slice(0, 240));
    }
  }

  if (CODE && typeof svc.smsLogin === 'function') {
    console.log('\n--- login.smsLogin ---');
    try {
      const out = await svc.smsLogin({ mobile: MOBILE, code: CODE });
      console.log('resolved:', JSON.stringify(out).slice(0, 300));
    } catch (e) {
      console.log('rejected:', String(e && (e.message || JSON.stringify(e))).slice(0, 200));
    }
  }
  process.exit(0);
}

main().catch((e) => { console.log('fatal:', e && e.message); process.exit(1); });
