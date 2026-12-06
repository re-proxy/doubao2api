// Capture the fully-signed request by calling the transport the SDK built.
//
// uQ's constructor does `this.request = new uz(config)`, and uz wraps an axios
// instance (uG -> axios.create) carrying all three interceptors:
//   A: set Content-Type/Accept/x-tt-passport-csrf-token, form-encode the body
//   B: add passport_jssdk_version / aid / language to params
//   +  signature middleware (x-tt-passport-aid-sign) when appKey && aid
//
// So `instance.request` IS an axios-like object. Calling its post() runs every
// interceptor, and our axios shim records the final URL/params/headers/body.
// That is the ground truth to compare our Python against.

const fs = require('fs');
const path = require('path');
const { JSDOM } = require('jsdom');

const ROOT = 'F:/Doubao_sandbox/doubao2api-client';
const CHUNK = 'F:/Doubao_sandbox/recon/bizpak/e00092_94.js';
const MOBILE = process.env.DOUBAO_MOBILE || '13700000000';
const OUT = path.join(ROOT, 'signer/captured_request.json');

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
// pretend to have a csrf cookie so interceptor A fills the header
w.document.cookie = 'passport_csrf_token=TESTCSRF1234567890';
// silence beacons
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
  // two-arg form: r.d(exports, {A: () => uQ})  -> the values are GETTERS
  // three-arg form: r.d(exports, {}, {MF: fn}) -> the values are the VALUES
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

// axios shim that ACTUALLY runs the interceptor chain in order
const finalRequests = [];
function axiosShim() {
  const reqChain = [];
  const resChain = [];
  const interceptors = {
    request: { use: (fn) => { reqChain.push(fn); } },
    response: { use: (ok, bad) => { resChain.push([ok, bad]); } },
  };

  async function run(cfg) {
    let current = { headers: {}, ...cfg };
    for (const fn of reqChain) {
      try {
        const out = await fn(current);
        if (out && typeof out === 'object') current = out;
      } catch (e) {
        console.log('  interceptor threw:', e && e.message);
      }
    }
    finalRequests.push({
      method: (current.method || 'get').toUpperCase(),
      url: current.url,
      headers: { ...(current.headers || {}) },
      params: { ...(current.params || {}) },
      data: typeof current.data === 'string' ? current.data : JSON.stringify(current.data),
    });
    let response = { data: { message: 'success', data: { error_code: 0 } },
                     status: 200, headers: {} };
    for (const [ok] of resChain) {
      try { response = await ok(response); } catch (e) { /* ignore */ }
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

// make ZZp (axios) available before the SDK modules load
const ax = axiosShim();
// inject as a pre-built module in the cache so `req('ZZp')` resolves without a factory
cache.ZZp = { id: 'ZZp', exports: { A: ax, default: ax, ...ax }, loaded: true };

async function main() {
  const UQ = req('SVJ').A;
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
  const sdk = new UQ(config);
  console.log('transport members:', Object.keys(sdk.request).join(','));

  const transport = sdk.request;
  // the wrapped axios instance is exposed as .request on uz, or the object itself
  const callable = typeof transport === 'function' ? transport
                 : (typeof transport.post === 'function' ? transport : null);
  console.log('callable:', callable ? (typeof transport === 'function' ? 'function' : 'axios-like') : 'NONE');

  const body = { mobile: MOBILE, type: 7 };
  try {
    if (typeof transport === 'function') {
      await transport({ url: '/passport/web/send_code/', method: 'POST', data: body });
    } else if (typeof transport.post === 'function') {
      await transport.post('/passport/web/send_code/', body, {});
    } else if (transport.request && typeof transport.request === 'function') {
      await transport.request({ url: '/passport/web/send_code/', method: 'POST', data: body });
    } else {
      console.log('no way to call the transport');
    }
  } catch (e) {
    console.log('call threw:', e && e.message);
  }

  console.log('\ncaptured:', finalRequests.length);
  for (const r of finalRequests) {
    console.log('  ', r.method, r.url);
    console.log('     data  :', r.data.slice(0, 200));
    const hk = Object.keys(r.headers);
    console.log('     header keys:', hk.join(','));
    for (const k of hk) {
      if (/sign|csrf|content-type|accept/i.test(k)) {
        console.log('       ', k, '=', String(r.headers[k]).slice(0, 70));
      }
    }
    console.log('     params:', JSON.stringify(r.params).slice(0, 300));
  }

  fs.writeFileSync(OUT, JSON.stringify(finalRequests, null, 1), 'utf8');
  console.log('\nwritten:', OUT);
}

main().catch((e) => console.log('fatal:', e && e.message));
