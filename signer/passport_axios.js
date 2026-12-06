// Make the passport chunk's axios dependency available, then capture the request.
//
// `e1` failed with "no module ZZp" — that module is axios (uU = r("ZZp");
// uU.A.create(...)). Our chunk does not ship it, so provide a minimal axios-like
// shim: `create(config)` returns an instance whose post/get record what they were
// asked to send. That is exactly what we want to capture anyway.

const fs = require('fs');
const { JSDOM } = require('jsdom');

const CHUNK = process.env.DOUBAO_PASSPORT_CHUNK
  || 'F:/Doubao_sandbox/recon/bizpak/e00092_94.js';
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
  const record = (method) => async (url, data, config = {}) => {
    captured.push({
      via: 'axios', method: method.toUpperCase(), url,
      headers: (config && config.headers) || {},
      data: data === undefined ? undefined : data,
      params: (config && config.params) || undefined,
    });
    return { data: { message: 'success', data: { error_code: 0 } }, status: 200,
             headers: {} };
  };
  const instance = {
    interceptors,
    request: async (cfg = {}) => {
      captured.push({ via: 'axios.request', method: (cfg.method || 'GET').toUpperCase(),
                      url: cfg.url, headers: cfg.headers || {},
                      data: cfg.data, params: cfg.params });
      return { data: { message: 'success', data: { error_code: 0 } }, status: 200,
               headers: {} };
    },
    get: record('get'),
    post: record('post'),
    put: record('put'),
    delete: record('delete'),
    defaults: { headers: {} },
    then: undefined,
  };
  const axios = {
    create: () => instance,
    request: instance.request,
    get: instance.get,
    post: instance.post,
    defaults: { headers: {} },
    interceptors,
  };
  axios.default = axios;
  return axios;
}

function buildRequire(w, ids) {
  const registry = w.rspackChunkapp_flow_desktop_framework;
  let moduleMap = null;
  for (const e of registry) {
    if (Array.isArray(e) && e.length >= 2 && typeof e[1] === 'object') { moduleMap = e[1]; break; }
  }
  const cache = {};
  const values = {};
  const req = (id) => {
    if (cache[id]) return cache[id].exports;
    if (values[id]) return values[id];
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
  // injected modules that this chunk expects from others
  // `var uU = r("ZZp"); uU.A.create(...)` -> the module exports { A: axios }
  const ax = axiosShim(w.__captured);
  values.ZZp = { A: ax, default: ax, ...ax };
  return { req, moduleMap };
}

function main() {
  const w = makeWindow();
  w.eval(fs.readFileSync(CHUNK, 'utf8'));
  const { req } = buildRequire(w, null);

  console.log('=== obfuscation (authoritative) ===');
  const helpers = req('lO');
  if (typeof helpers.MF === 'function') {
    console.log('MF ->', JSON.stringify(helpers.MF({ mobile: MOBILE, type: 7 },
                                                   ['mobile', 'type'])));
  }

  console.log('\n=== pass class ===');
  let Ctor = null;
  try {
    const mod = req('e1');
    for (const k of Object.keys(mod)) {
      if (typeof mod[k] === 'function') { Ctor = mod[k]; console.log('ctor from', k); break; }
    }
  } catch (e) {
    console.log('e1:', e.message);
  }
  if (!Ctor) {
    try {
      const mod = req('QV');
      for (const k of Object.keys(mod)) {
        if (typeof mod[k] === 'function') { Ctor = mod[k]; console.log('ctor from QV', k); break; }
      }
    } catch (e) {
      console.log('QV:', e.message);
    }
  }

  if (Ctor) {
    try {
      const sdk = new Ctor({
        aid: '497858',
        host: 'https://www.doubao.com',
        generalParams: { aid: '497858', device_platform: 'web' },
        enableExternalSecondVerify: true,
        enableMultiSids: true,
        extendedFields: false,
        browserInfo: { useBitReport: false },
        encryptParams: (e) => e,
      });
      console.log('constructed; members:', Object.keys(sdk).join(','));
      const groups = ['aff', 'mobile', 'notLogin', 'password', 'affSuper'];
      for (const g of groups) {
        if (sdk[g]) console.log(`  ${g}:`, Object.keys(sdk[g]).join(','));
      }
      for (const g of groups) {
        const t = sdk[g];
        if (!t) continue;
        for (const name of ['sendCode', 'smsLogin', 'notLoginSendCode']) {
          if (typeof t[name] === 'function') {
            console.log(`\ncalling ${g}.${name}(${MOBILE})`);
            Promise.resolve(t[name](MOBILE)).then(
              (r) => console.log('  resolved:', JSON.stringify(r).slice(0, 160)),
              (e) => console.log('  rejected:', e && e.message));
          }
        }
      }
    } catch (e) {
      console.log('construct failed:', e.message);
    }
  }

  setTimeout(() => {
    console.log('\n=== captured:', w.__captured.length, '===');
    for (const c of w.__captured) {
      console.log('\n' + c.via, c.method, c.url);
      if (c.params) console.log('  params:', JSON.stringify(c.params));
      console.log('  headers:', JSON.stringify(c.headers));
      console.log('  data   :', typeof c.data === 'string' ? c.data : JSON.stringify(c.data));
    }
  }, 900);
}

main();
