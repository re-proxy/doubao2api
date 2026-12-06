// Does 1003 (手机号错误) actually vary with the number?
//
// The Python path signs the obfuscated body and gets 3052 everywhere, while the SDK
// gets 1003 — so the SDK is encoding something differently. Rather than keep guessing,
// ask the SDK itself for several numbers and compare the verdicts. If a malformed
// number gives a DIFFERENT code, 1003 really is parsing `mobile`; if all are 1003, the
// field is not being read and the fix is elsewhere.

const fs = require('fs');
const path = require('path');
const { JSDOM } = require('jsdom');

const ROOT = 'F:/Doubao_sandbox/doubao2api-client';
const CHUNK = 'F:/Doubao_sandbox/recon/bizpak/e00092_94.js';
const CSRF = process.env.DOUBAO_CSRF || '';
const NUMBERS = (process.env.DOUBAO_NUMBERS
  || '13700000000,1370000,137abc0000,00000000000').split(',');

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

const UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
         + '(KHTML, like Gecko) Chrome/147.0.0.0 Safari/537.36';

function axiosShim() {
  const reqChain = []; const resChain = [];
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

    let status = 0, text = '';
    try {
      const res = await fetch(url, { method: (cur.method || 'post').toUpperCase(),
                                     headers, body: String(cur.data || '') });
      status = res.status; text = await res.text();
    } catch (e) { return { data: {}, status: 0, _err: e.message }; }

    let parsed = {}; try { parsed = JSON.parse(text); } catch {}
    let response = { data: parsed, status, headers: {}, _body: String(cur.data || '') };
    for (const fn of resChain) { try { response = await fn(response); } catch {} }
    return response;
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

  const results = [];
  for (const raw of NUMBERS) {
    const num = raw.trim();
    let code = '', desc = '', body = '';
    try {
      const out = await transport.post('/passport/web/send_code/',
                                      { mobile: num, type: 7 }, {});
      const inner = (out.data && out.data.data) || {};
      code = inner.error_code !== undefined ? inner.error_code : 'NOCODE';
      desc = inner.description || out.data.message || '';
      body = out._body || '';
    } catch (e) {
      const d = (e && e.data) || {};
      code = d.error_code !== undefined ? d.error_code : ('THREW:' + String(e && e.message).slice(0,20));
      desc = d.description || '';
    }
    results.push({ num, code, desc: String(desc).slice(0, 30), body: body.slice(0, 60) });
    console.log('  %-14s -> %-8s %-28s %s',
                num || '(empty)', code, desc.slice(0, 26), body.slice(0, 42));
    await new Promise((r) => setTimeout(r, 4000));
  }

  const codes = new Set(results.map((r) => String(r.code)));
  console.log('\ndistinct codes:', [...codes].join(', '));
  if (codes.size === 1) {
    console.log('=> the verdict does NOT depend on the number: `mobile` is not parsed.');
  } else {
    console.log('=> the verdict DOES depend on the number: 1003 is a real field check.');
  }
  process.exit(0);
}

main().catch((e) => { console.log('fatal:', e && e.message); process.exit(1); });
