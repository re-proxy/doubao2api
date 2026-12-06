// Which method does the desktop login dialog actually call, and on which service?
//
// J0h exports class `w` — the login service. Its constructor takes {request} and
// defines baseSendMobileCode / sendMobileCode / loginByMobile etc. Print every
// method name and, for each, the URL it would request, by running it against a
// recording request().
//
// This settles whether the real flow is /send_activation_code/ (x8) or
// /passport/web/send_code/ (r8), which is the discrepancy between our code and the
// client.

const fs = require('fs');
const path = require('path');
const { JSDOM } = require('jsdom');

const ROOT = 'F:/Doubao_sandbox/doubao2api-client';
const CHUNK = 'F:/Doubao_sandbox/recon/bizpak/e00092_94.js';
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
  for (const k of Object.keys(def)) {
    if (Object.prototype.hasOwnProperty.call(exports, k)) continue;
    Object.defineProperty(exports, k,
      { enumerable: true, value: def[k], writable: true, configurable: true });
  }
};
req.r = (x) => { Object.defineProperty(x, '__esModule', { value: true }); };
req.n = (m) => { const g = m && m.__esModule ? () => m.default : () => m; g.a = g; return g; };
req.o = (o, k) => Object.prototype.hasOwnProperty.call(o, k);
req.t = (v) => v; req.u = (p) => p; req.e = () => Promise.resolve(req);
req.bind = (fn) => fn; req.g = w;

// route tables for reference
const routes = req('sR');
console.log('=== route values ===');
for (const table of ['x8', 'r8', 'P0', 'oO']) {
  const t = routes[table];
  if (!t) continue;
  for (const key of ['SEND_MOBILE_CODE', 'MOBILE_CODE_URL', 'MOBILE_CODE_URL_V2',
                     'SMS_LOGIN', 'CHECK_MOBILE_CODE', 'VERIFY_MOBILE_CODE']) {
    if (t[key]) console.log(`  ${table}.${key} = ${t[key]}`);
  }
}

// the login service
const Login = req('J0h').A;
console.log('\n=== J0h.A methods ===');
const recorded = [];
const fakeRequest = (cfg) => {
  recorded.push(cfg);
  return Promise.resolve({ message: 'success', data: { error_code: 0 } });
};
const svc = new Login({ request: fakeRequest });

const methods = Object.getOwnPropertyNames(Object.getPrototypeOf(svc))
  .concat(Object.keys(svc))
  .filter((k, i, arr) => arr.indexOf(k) === i && k !== 'constructor');

for (const name of methods) {
  const value = svc[name];
  if (typeof value !== 'function') continue;
  console.log(`  ${name} (arity ${value.length})`);
}

console.log('\n=== invoking SMS-related methods to see their URL ===');
(async () => {
  for (const name of methods) {
    if (typeof svc[name] !== 'function') continue;
    if (!/mobile|code|send|login/i.test(name)) continue;
    recorded.length = 0;
    try {
      await svc[name]({ mobile: MOBILE, type: 7, code: '123456' });
    } catch (e) {
      // expected for methods needing different args
    }
    for (const cfg of recorded) {
      console.log(`  ${name} -> ${cfg.method} ${cfg.url}`);
      if (cfg.data) console.log(`     data: ${JSON.stringify(cfg.data).slice(0, 200)}`);
    }
    if (!recorded.length) console.log(`  ${name} -> (no request)`);
  }
})();
