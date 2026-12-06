// Instantiate the REAL passport SDK (module SVJ, export A = class uQ) and let it
// build the send_code request; capture it via the axios shim.
//
// Earlier I constructed the class from module e1, which is a sub-service, not the
// top-level SDK — that is why `this.request` was missing. The bundle says:
//     SVJ: r.d(t, {A: () => uQ})
//     class uQ { constructor(e,t) { this.request = new uz(e); ... } }
// and sub-services are built as `this.password = new <sub>({...e, request:this.request})`.

const fs = require('fs');
const path = require('path');
const { JSDOM } = require('jsdom');

const ROOT = 'F:/Doubao_sandbox/doubao2api-client';
const CHUNK = 'F:/Doubao_sandbox/recon/bizpak/e00092_94.js';
const SDK = path.join(ROOT, 'signer/vendor/webmssdk.js');
const MOBILE = process.env.DOUBAO_MOBILE || '13800000000';

function makeWindow() {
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
  w.__captured = [];
  return w;
}

function axiosShim(captured) {
  const interceptors = { request: { use: () => {} }, response: { use: () => {} } };
  const record = (method) => async (url, data, config = {}) => {
    captured.push({
      via: method, url,
      headers: (config && config.headers) || {},
      params: (config && config.params) || undefined,
      data,
    });
    return { data: { message: 'success', data: { error_code: 0 } },
             status: 200, headers: {} };
  };
  const instance = {
    interceptors,
    get: record('GET'), post: record('POST'), put: record('PUT'),
    request: async (cfg = {}) => {
      captured.push({ via: 'request', method: (cfg.method || 'GET').toUpperCase(),
                      url: cfg.url, headers: cfg.headers || {},
                      params: cfg.params, data: cfg.data });
      return { data: { message: 'success', data: { error_code: 0 } },
               status: 200, headers: {} };
    },
    defaults: { headers: {} },
  };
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
  w.eval(fs.readFileSync(SDK, 'utf8'));
  w.eval(fs.readFileSync(CHUNK, 'utf8'));
  const { req } = buildRequire(w);

  const mod = req('SVJ');
  const Ctor = mod.A || mod.default;
  console.log('SVJ export A is', typeof Ctor, Ctor && Ctor.name);

  const sdk = new Ctor({
    aid: 497858,
    host: 'https://www.doubao.com',
    isBoe: false,
    generalParams: { aid: 497858, device_platform: 'web' },
    enableExternalSecondVerify: false,
    enableMultiSids: true,
    extendedFields: false,
    browserInfo: { useBitReport: false },
  });
  console.log('constructed; members:', Object.keys(sdk).join(','));

  const api = sdk.password;
  if (!api) { console.log('no password service'); return; }
  console.log('password methods:', Object.keys(api).join(','));

  try {
    const r = await api.sendCode(MOBILE);
    console.log('sendCode ok:', JSON.stringify(r).slice(0, 200));
  } catch (e) {
    console.log('sendCode failed:', e && (e.message || JSON.stringify(e)));
  }

  await new Promise((r) => setTimeout(r, 500));
  console.log('\n=== captured:', w.__captured.length, '===');
  for (const c of w.__captured) {
    console.log('\n' + c.via, c.url);
    if (c.params) console.log('  params :', JSON.stringify(c.params));
    console.log('  headers:', JSON.stringify(c.headers));
    console.log('  data   :', typeof c.data === 'string' ? c.data : JSON.stringify(c.data));
  }
}

main().catch((e) => console.log('fatal:', e && (e.message || e)));
