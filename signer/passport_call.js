// Load the vendor webmssdk first (the SDK refuses to run without "bdms or mssdk"),
// then drive passport password.sendCode and capture the exact request.
//
// Progress so far:
//   * obfuscation confirmed identical to our implementation
//   * the passport class constructs and exposes the whole API tree
//     (login / qrcodeLogin / affLogin / register / password / bind / oauth ...)
//   * it needs `window.byted_acrawler` (mssdk) present, which we already vendor
//
// With the SDK loaded we no longer need to infer anything: it builds the request.

const fs = require('fs');
const path = require('path');
const { JSDOM } = require('jsdom');

const ROOT = 'F:/Doubao_sandbox/doubao2api-client';
const CHUNK = process.env.DOUBAO_PASSPORT_CHUNK
  || 'F:/Doubao_sandbox/recon/bizpak/e00092_94.js';
const SDK = path.join(ROOT, 'signer/vendor/webmssdk.js');
const MOBILE = process.env.DOUBAO_MOBILE || '13800000000';

function makeWindow() {
  const dom = new JSDOM('<!doctype html><html><body></body></html>', {
    url: 'https://www.doubao.com/chat/',
    referrer: 'https://www.doubao.com/',
    runScripts: 'outside-only',
    pretendToBeVisual: true,
  });
  const w = dom.window;
  w.crypto = w.crypto || {};
  if (!w.crypto.getRandomValues) {
    w.crypto.getRandomValues = (a) => {
      for (let i = 0; i < a.length; i++) a[i] = Math.floor(Math.random() * 256);
      return a;
    };
  }
  w.__captured = [];
  return w;
}

function axiosShim(captured) {
  const interceptors = { request: { use: () => {} }, response: { use: () => {} } };
  const mk = (method) => async (url, data, config = {}) => {
    captured.push({ via: 'axios', method: method.toUpperCase(), url,
                    headers: (config && config.headers) || {},
                    data, params: (config && config.params) || undefined });
    return { data: { message: 'success', data: { error_code: 0 } }, status: 200, headers: {} };
  };
  const instance = { interceptors, get: mk('get'), post: mk('post'),
                     request: async (cfg = {}) => {
                       captured.push({ via: 'axios.request',
                                       method: (cfg.method || 'GET').toUpperCase(),
                                       url: cfg.url, headers: cfg.headers || {},
                                       data: cfg.data, params: cfg.params });
                       return { data: { message: 'success', data: { error_code: 0 } },
                                status: 200, headers: {} };
                     },
                     defaults: { headers: {} } };
  const axios = { create: () => instance, defaults: { headers: {} }, interceptors,
                  get: instance.get, post: instance.post, request: instance.request };
  axios.default = axios;
  return axios;
}

function buildRequire(w) {
  const registry = w.rspackChunkapp_flow_desktop_framework;
  let moduleMap = null;
  for (const e of registry) {
    if (Array.isArray(e) && e.length >= 2 && typeof e[1] === 'object') { moduleMap = e[1]; break; }
  }
  const cache = {};
  const values = {};
  const req = (id) => {
    if (values[id]) return values[id];
    if (cache[id]) return cache[id].exports;
    const factory = moduleMap[id];
    if (typeof factory !== 'function') throw new Error('no module ' + id);
    const mod = { id, exports: {}, loaded: false };
    cache[id] = mod;
    factory(mod, mod.exports, req);
    mod.loaded = true;
    return mod.exports;
  };
  req.d = (exports, a, b) => {
    const def = b || a;
    if (!def || typeof def !== 'object') return;
    const asValue = Boolean(b);
    for (const k of Object.keys(def)) {
      if (Object.prototype.hasOwnProperty.call(exports, k)) continue;
      const g = def[k];
      if (asValue || typeof g !== 'function') {
        Object.defineProperty(exports, k, { enumerable: true, value: g, writable: true, configurable: true });
      } else {
        Object.defineProperty(exports, k, { enumerable: true, get: g });
      }
    }
  };
  req.r = (x) => { Object.defineProperty(x, '__esModule', { value: true }); };
  req.n = (m) => { const g = m && m.__esModule ? () => m.default : () => m; g.a = g; return g; };
  req.o = (o, k) => Object.prototype.hasOwnProperty.call(o, k);
  req.t = (v) => v;
  req.u = (p) => p;
  req.e = () => Promise.resolve();
  req.bind = (fn) => fn;
  req.g = w;
  const ax = axiosShim(w.__captured);
  values.ZZp = { A: ax, default: ax, ...ax };
  return { req, moduleMap };
}

async function main() {
  const w = makeWindow();

  // 1. mssdk first — the passport SDK checks for it at construction
  try {
    w.eval(fs.readFileSync(SDK, 'utf8'));
    console.log('mssdk loaded:', Boolean(w.byted_acrawler),
                w.byted_acrawler ? Object.keys(w.byted_acrawler).slice(0, 6).join(',') : '');
  } catch (e) {
    console.log('mssdk eval failed:', e.message);
  }

  // 2. the passport chunk
  w.eval(fs.readFileSync(CHUNK, 'utf8'));
  const { req } = buildRequire(w);

  const helpers = req('lO');
  console.log('MF (authoritative):',
              JSON.stringify(helpers.MF({ mobile: MOBILE, type: 7 }, ['mobile', 'type'])));

  // 3. construct and call
  const mod = req('e1');
  const Ctor = Object.values(mod).find((v) => typeof v === 'function');
  const sdk = new Ctor({
    aid: 497858,
    host: 'https://www.doubao.com',
    generalParams: { aid: 497858, device_platform: 'web' },
    enableExternalSecondVerify: true,
    enableMultiSids: true,
    extendedFields: false,
    browserInfo: { useBitReport: false },
  });
  console.log('top-level members:', Object.keys(sdk).length);

  const api = sdk.password;
  console.log('password methods:', Object.keys(api).join(','));
  // sendCode 内部调用 this.request({url, method, data})；
  // 手动复刻这一次调用，拿到 SDK 真正发出的内容
  try {
    console.log('--- direct request() ---');
    const out = await api.request({
      url: '/passport/web/send_code/',
      method: 'POST',
      data: { mobile: MOBILE, type: 7 },
    });
    console.log('request resolved:', JSON.stringify(out).slice(0, 200));
  } catch (e) {
    console.log('request rejected:', e && (e.message || JSON.stringify(e)));
  }

  await new Promise((r) => setTimeout(r, 600));
  console.log('\n=== captured:', w.__captured.length, '===');
  for (const c of w.__captured) {
    console.log('\n' + c.via, c.method, c.url);
    if (c.params) console.log('  params :', JSON.stringify(c.params));
    console.log('  headers:', JSON.stringify(c.headers));
    console.log('  data   :', typeof c.data === 'string' ? c.data : JSON.stringify(c.data));
  }
}

main().catch((e) => {
  console.log('fatal:', e && (e.message || e));
});
