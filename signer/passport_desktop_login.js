// Drive the DESKTOP login service (module e1) through the real transport.
//
// The bundle shows exactly what it does:
//     sendCode  -> P0.SEND_MOBILE_CODE  (= /passport/aff/web/mobile/send_code/)
//                  body = MF({mobile, type:7, ...extra}, ["mobile","type"])
//     smsLogin  -> P0.SMS_LOGIN         (= /passport/aff/web/mobile/sms_login/)
//                  body = MF({mobile, code, need_frozen_user:0, type:7, ...},
//                            ["mobile","type","code"])
//
// The transport (uz -> uG) form-encodes the body, adds the jssdk query params and
// signs it. Letting it POST for real is the only way to know whether the P0 family
// accepts us — it reported "4 参数错误" before, which is a FIELD error, not a block.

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
if (CSRF) w.document.cookie = 'passport_csrf_token=' + CSRF;

try {
  const canvas = require('@napi-rs/canvas');
  w.HTMLCanvasElement.prototype.getContext = function (type) {
    if (type === '2d') return canvas.createCanvas(300, 150).getContext('2d');
    return {
      getParameter: (p) => (p === 7938 ? 'WebGL 1.0' : 'v' + p),
      getExtension: () => null, getSupportedExtensions: () => [],
      getShaderPrecisionFormat: () => ({ precision: 23, rangeMin: 127, rangeMax: 127 }),
      createBuffer: () => ({}), bindBuffer() {}, bufferData() {},
      createProgram: () => ({}), createShader: () => ({}), shaderSource() {},
      compileShader() {}, attachShader() {}, linkProgram() {}, useProgram() {},
      drawArrays() {}, clearColor() {}, clear() {}, enable() {},
      getUniformLocation: () => ({}), getAttribLocation: () => 0, uniform2f() {},
    };
  };
  w.HTMLCanvasElement.prototype.toDataURL = function () {
    try {
      const c = canvas.createCanvas(300, 150);
      const x = c.getContext('2d');
      x.fillStyle = '#f60'; x.fillRect(0, 0, 300, 150);
      x.font = '16px sans-serif'; x.fillStyle = '#069'; x.fillText('doubao', 10, 30);
      return c.toDataURL('image/png');
    } catch { return 'data:image/png;base64,00'; }
  };
} catch (e) { console.log('canvas stub only:', e.message); }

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
      catch (e) { console.log('  interceptor err:', e && e.message); }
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
    console.log('  body:', String(current.data || '').slice(0, 200));
    console.log('  aid/sign params:', Object.keys(params).length);
    for (const k of ['aid', 'sign', 'qs', 'passport_jssdk_version',
                     'passport_jssdk_type', 'ts']) {
      if (params[k] !== undefined) console.log('    ' + k + ' =', String(params[k]).slice(0, 40));
    }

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
    console.log('  [RESPONSE]', status, text.slice(0, 300));
    let parsed = {};
    try { parsed = JSON.parse(text); } catch {}
    let response = { data: parsed, status, headers: {} };
    for (const fn of resChain) { try { response = await fn(response); } catch {} }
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
  const transport = new UQ({
    aid: 497858,
    appKey: '2094abfccfaeaffd24c622475fba10',
    host: 'https://www.doubao.com',
    browserInfo: { useBitReport: false },
    extendedFields: false,
    generalParams: { device_platform: 'web' },
    enableExternalSecondVerify: false,
    enableMultiSids: true,
  }).request;

  // the desktop login service lives on module e1's aggregate class
  const Aggregate = req('e1').A;
  console.log('e1.A arity:', Aggregate.length);
  const config = {
    aid: 497858,
    appKey: '2094abfccfaeaffd24c622475fba10',
    host: 'https://www.doubao.com',
    originHost: 'https://www.doubao.com',
    browserInfo: { useBitReport: false },
    extendedFields: false,
    generalParams: { device_platform: 'web' },
    request: transport,
  };
  let agg;
  try {
    agg = new Aggregate(config);
  } catch (e) {
    console.log('aggregate failed:', e && e.message);
  }
  if (agg) {
    console.log('aggregate members:', Object.keys(agg).join(','));
    for (const name of Object.keys(agg)) {
      const svc = agg[name];
      if (svc && typeof svc === 'object') {
        const fns = Object.keys(svc).filter((k) => typeof svc[k] === 'function');
        if (fns.length) console.log('  ' + name + ' ->', fns.join(','));
      }
    }
  }

  // Call the desktop sendCode directly through the service if available,
  // else post the exact body the bundle specifies.
  // attach the callable transport so the services can find `this.request`
  const callable = (cfg) => transport.post(cfg.url, cfg.data, {});
  for (const name of Object.keys(agg || {})) {
    const svc = agg[name];
    if (svc && typeof svc === 'object' && svc.request === undefined) {
      try { Object.defineProperty(svc, "request", { value: callable, writable: true, configurable: true }); } catch {}
    }
  }
  const svc = agg && (agg.login || agg.password);
  if (svc && typeof svc.sendCode === 'function') {
    console.log('\n--- service sendCode ---');
    try {
      const out = await svc.sendCode({ mobile: MOBILE });
      console.log('resolved:', JSON.stringify(out).slice(0, 200));
    } catch (e) {
      console.log('rejected:', String(e && (e.message || JSON.stringify(e))).slice(0, 200));
    }
  } else {
    console.log('\n(service not reachable; posting the bundle-specified body directly)');
    const lO = req('lO');
    const body = lO.MF({ mobile: MOBILE, type: 7 }, ['mobile', 'type']);
    console.log('MF body:', JSON.stringify(body));
    await transport.post('/passport/aff/web/mobile/send_code/', body, {});
  }

  if (CODE && svc && typeof svc.smsLogin === 'function') {
    console.log('\n--- service smsLogin ---');
    try {
      const out = await svc.smsLogin({ mobile: MOBILE, code: CODE,
                                       need_frozen_user: 0 });
      console.log('resolved:', JSON.stringify(out).slice(0, 300));
    } catch (e) {
      console.log('rejected:', String(e && (e.message || JSON.stringify(e))).slice(0, 200));
    }
  }
  process.exit(0);
}

main().catch((e) => { console.log('fatal:', e && e.message); process.exit(1); });
