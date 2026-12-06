// The services attach themselves to the CONFIG object, not the instance.
//
// uQ's constructor runs:
//     ;[eI,eC,uM,ex,ux,uN,uA,eR,uq].forEach(n => new n({init:e, request:t, type:r}).init())
// where `e` is the config we passed in. Their `init()` does `this.initProps.pass/<...> = ...`,
// i.e. they hang the services off that config object.
//
// So: keep a reference to the config, construct the SDK, then call
// config.password.sendCode(...) — and capture what it sends.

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
  const noop = () => {};
  const interceptors = { request: { use: noop }, response: { use: noop } };
  const mk = (method) => async (url, data, cfg = {}) => {
    captured.push({ via: method.toUpperCase(), url,
                    headers: (cfg && cfg.headers) || {},
                    params: (cfg && cfg.params) || undefined, data });
    return { data: { message: 'success', data: { error_code: 0 } }, status: 200, headers: {} };
  };
  const instance = {
    interceptors, get: mk('get'), post: mk('post'), put: mk('put'),
    request: async (cfg = {}) => {
      captured.push({ via: 'REQUEST', method: (cfg.method || 'get').toUpperCase(),
                      url: cfg.url, headers: cfg.headers || {},
                      params: cfg.params, data: cfg.data });
      return { data: { message: 'success', data: { error_code: 0 } }, status: 200, headers: {} };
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
  const cache = {}; const values = {};
  const req = (id) => {
    if (values[id]) return values[id];
    if (cache[id]) return cache[id].exports;
    const f = moduleMap[id];
    if (typeof f !== 'function') throw new Error('no module ' + id);
    const mod = { id, exports: {} };
    cache[id] = mod;
    f(mod, mod.exports, req);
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
  req.t = (v) => v; req.u = (p) => p; req.e = () => Promise.resolve();
  req.bind = (fn) => fn; req.g = w;
  const ax = axiosShim(w.__captured);
  values.ZZp = { A: ax, default: ax, ...ax };
  return { req };
}

async function main() {
  const w = makeWindow();
  w.eval(fs.readFileSync(SDK, 'utf8'));
  w.eval(fs.readFileSync(CHUNK, 'utf8'));
  const { req } = buildRequire(w);

  const Ctor = req('SVJ').A;

  // keep the config: the services are attached to it during construction
  const config = {
    aid: 497858,
    appKey: '2094abfccfaeaffd24c622475fba10',
    host: 'https://www.doubao.com',
    browserInfo: { useBitReport: false },
    extendedFields: false,
    generalParams: { device_platform: 'web' },
    enableExternalSecondVerify: false,
    enableMultiSids: true,
  };
  // plugins run inside the constructor; surface any failure instead of swallowing it
  const origWarn = console.error;
  process.on('uncaughtException', (e) => console.log('[uncaught]', e && e.message));
  let sdk;
  try {
    sdk = new Ctor(config);
  } catch (e) {
    console.log('constructor threw:', e && e.message);
  }
  console.log('instance members:', Object.keys(sdk).join(','));
  console.log('CONFIG members  :', Object.keys(config).join(','));

  const api = config.password || config.login || null;
  if (!api) {
    console.log('\nno service found on the config object either');
    return;
  }
  console.log('\nservice methods:', Object.keys(api).join(','));

  for (const name of ['sendCode', 'baseSendMobileCode', 'smsLogin']) {
    if (typeof api[name] !== 'function') continue;
    console.log(`\ncalling ${name}(${MOBILE})`);
    try {
      const r = await api[name](MOBILE);
      console.log('  ->', JSON.stringify(r).slice(0, 160));
    } catch (e) {
      console.log('  !', e && (e.message || JSON.stringify(e)));
    }
  }

  await new Promise((r) => setTimeout(r, 400));
  console.log('\n=== captured:', w.__captured.length, '===');
  for (const c of w.__captured) {
    console.log('\n' + c.via, c.url);
    if (c.params) console.log('  params :', JSON.stringify(c.params).slice(0, 600));
    if (c.headers) console.log('  headers:', JSON.stringify(c.headers).slice(0, 400));
    if (c.data !== undefined) {
      console.log('  data   :', typeof c.data === 'string' ? c.data : JSON.stringify(c.data).slice(0, 300));
    }
  }
}

main().catch((e) => console.log('fatal:', e && (e.message || e)));
