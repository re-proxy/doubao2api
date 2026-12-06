// POST through the SDK's own transport (no service wrapper).
//
// The transport (uz -> uG -> axios) already carries all three interceptors, so
// `sdk.request.post(url, body, {})` produces the production request. Give it a
// real network adapter and read the server's answer.

const fs = require('fs');
const path = require('path');
const { JSDOM } = require('jsdom');

const ROOT = 'F:/Doubao_sandbox/doubao2api-client';
const CHUNK = 'F:/Doubao_sandbox/recon/bizpak/e00092_94.js';
const MOBILE = process.env.DOUBAO_MOBILE || '13700000000';
const CSRF = process.env.DOUBAO_CSRF || '';

const dom = new JSDOM('<!doctype html><html><body></body></html>', {
  url: 'https://www.doubao.com/chat/',
  referrer: 'https://www.doubao.com/',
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

// A real canvas makes the fingerprint non-empty; the server answers a bare 3052
// when webgl/canvas data is missing, which is the last thing left to fix.
try {
  const canvas = require('@napi-rs/canvas');
  const origGetContext = w.HTMLCanvasElement.prototype.getContext;
  w.HTMLCanvasElement.prototype.getContext = function (type, opts) {
    if (type === '2d') {
      const c = canvas.createCanvas(300, 150);
      return c.getContext('2d');
    }
    // webgl: return a small object with the calls the fingerprinter probes
    return {
      getParameter: (p) => (p === 7938 ? 'WebGL 1.0' : 'vendor-' + p),
      getExtension: () => null,
      getSupportedExtensions: () => [],
      getShaderPrecisionFormat: () => ({ precision: 23, rangeMin: 127, rangeMax: 127 }),
      createBuffer: () => ({}), bindBuffer: () => {}, bufferData: () => {},
      createProgram: () => ({}), createShader: () => ({}), shaderSource: () => {},
      compileShader: () => {}, attachShader: () => {}, linkProgram: () => {},
      useProgram: () => {}, drawArrays: () => {}, clearColor: () => {},
      clear: () => {}, enable: () => {}, getUniformLocation: () => ({}),
      getAttribLocation: () => 0, uniform2f: () => {},
    };
  };
  w.HTMLCanvasElement.prototype.toDataURL = function () {
    try {
      const c = canvas.createCanvas(300, 150);
      const ctx = c.getContext('2d');
      ctx.fillStyle = '#f60';
      ctx.fillRect(0, 0, 300, 150);
      ctx.font = '16px sans-serif';
      ctx.fillStyle = '#069';
      ctx.fillText('doubao', 10, 30);
      return c.toDataURL('image/png');
    } catch {
      return 'data:image/png;base64,00';
    }
  };
  console.log('canvas: real (@napi-rs/canvas)');
} catch (e) {
  console.log('canvas: stub only —', e.message);
}
if (CSRF) w.document.cookie = 'passport_csrf_token=' + CSRF;
w.XMLHttpRequest = class { open() {} setRequestHeader() {} send() {} abort() {}
  addEventListener() {} getAllResponseHeaders() { return ''; } };
w.fetch = async () => ({ ok: true, status: 200, headers: { get: () => 'application/json' },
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
  const reqChain = [];
  const resChain = [];
  const interceptors = {
    request: { use: (fn) => reqChain.push(fn) },
    response: { use: (ok) => resChain.push(ok) },
  };
  async function run(cfg) {
    let current = { headers: {}, ...cfg };
    for (const fn of reqChain) {
      try { const out = await fn(current); if (out && typeof out === 'object') current = out; }
      catch (e) { console.log('  interceptor error:', e && e.message); }
    }
    const params = current.params || {};
    const qs = Object.keys(params)
      .filter((k) => params[k] !== undefined && params[k] !== '')
      .map((k) => encodeURIComponent(k) + '=' + encodeURIComponent(params[k])).join('&');
    const url = 'https://www.doubao.com' + current.url + (qs ? '?' + qs : '');
    const headers = {};
    for (const [k, v] of Object.entries(current.headers || {})) {
      if (typeof v === 'string') headers[k] = v;
    }
    headers['User-Agent'] = UA;
    headers['Origin'] = 'https://www.doubao.com';
    headers['Referer'] = 'https://www.doubao.com/chat/';

    console.log('\n[REQUEST]', (current.method || 'post').toUpperCase(), current.url);
    console.log('  headers:');
    for (const k of Object.keys(headers)) {
      if (/sign|csrf|content-type|accept|trace/i.test(k)) {
        console.log('   ', k, '=', String(headers[k]).slice(0, 76));
      }
    }
    console.log('  params:', Object.keys(params).length, '-', Object.keys(params).join(','));
    console.log('  body  :', String(current.data || '').slice(0, 120));

    let status = 0, text = '';
    try {
      const res = await fetch(url, {
        method: (current.method || 'post').toUpperCase(), headers,
        body: String(current.data || ''),
      });
      status = res.status;
      text = await res.text();
    } catch (e) {
      console.log('  fetch failed:', e.message);
      return { data: {}, status: 0, headers: {} };
    }
    console.log('\n[RESPONSE]', status);
    console.log(' ', text.slice(0, 400));
    let parsed = {};
    try { parsed = JSON.parse(text); } catch {}
    let response = { data: parsed, status, headers: {} };
    for (const fn of resChain) {
      try { response = await fn(response); } catch { /* error responses reject by design */ }
    }
    return response;
  }
  const instance = {
    interceptors,
    get: (url, cfg) => run({ url, method: 'get', ...(cfg || {}) }),
    post: (url, data, cfg) => run({ url, method: 'post', data, ...(cfg || {}) }),
    put: (url, data, cfg) => run({ url, method: 'put', data, ...(cfg || {}) }),
    request: (cfg) => run(cfg),
    defaults: { headers: {} },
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
  const sdk = new UQ({
    aid: 497858,
    appKey: '2094abfccfaeaffd24c622475fba10',
    host: 'https://www.doubao.com',
    browserInfo: { useBitReport: false },
    extendedFields: false,
    generalParams: { device_platform: 'web' },
    enableExternalSecondVerify: false,
    enableMultiSids: true,
  });
  console.log('transport ready:', Object.keys(sdk.request).join(','));

  // The transport expects `data` as an OBJECT: it form-encodes it itself. Passing a
  // string made it iterate the string's indices (0=m&1=o&2=b...), which is how the
  // earlier run produced a mangled body.
  const body = { mobile: MOBILE, type: 7 };
  try {
    await sdk.request.post('/passport/web/send_code/', body, {});
  } catch (e) {
    console.log('\nrejected:', String(e && (e.message || JSON.stringify(e))).slice(0, 200));
  }
  process.exit(0);
}

main().catch((e) => { console.log('fatal:', e && e.message); process.exit(1); });
