// Call the login service directly: J0h exports class `w`, whose constructor takes
// `{ request }` and whose method is `baseSendMobileCode({ mobile, type })`.
//
// This bypasses the plugin assembly that never ran (the sub-services are attached by
// other chunks that we stub out). The class itself contains everything sendCode does:
//     url  : sR.x8.MOBILE_CODE_URL  -> /send_activation_code/
//     data : MF({mobile, type}, ["mobile","type"])
//
// We supply our own `request` that logs what would hit the wire, so the exact
// endpoint + body can be read without any inference.

const fs = require('fs');
const path = require('path');
const { JSDOM } = require('jsdom');

const ROOT = 'F:/Doubao_sandbox/doubao2api-client';
const CHUNK = 'F:/Doubao_sandbox/recon/bizpak/e00092_94.js';
const LOG = path.join(ROOT, 'signer/passport_run.log');
const MOBILE = process.env.DOUBAO_MOBILE || '13800000000';

const lines = [];
function log(...a) {
  const s = a.map((x) => (typeof x === 'string' ? x : JSON.stringify(x))).join(' ');
  lines.push(s); console.log(s);
}
process.on('uncaughtException', (e) => log('!! uncaught:', e && e.message));
process.on('unhandledRejection', (r) => log('!! rejection:', r && (r.message || r)));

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
// silence the risk-control beacons; they are not what we are measuring
w.XMLHttpRequest = class { open() {} setRequestHeader() {} send() {} abort() {}
  addEventListener() {} getAllResponseHeaders() { return ''; } getResponseHeader() { return ''; } };
w.fetch = async () => ({ ok: true, status: 200,
  headers: { get: () => 'application/json' },
  json: async () => ({ message: 'success', data: {} }),
  text: async () => '{"message":"success","data":{}}' });

w.eval(fs.readFileSync(path.join(ROOT, 'signer/vendor/webmssdk.js'), 'utf8'));
w.eval(fs.readFileSync(CHUNK, 'utf8'));

const registry = w.rspackChunkapp_flow_desktop_framework || [];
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
  cache[id] = mod; f(mod, mod.exports, req); return mod.exports;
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
req.t = (v) => v; req.u = (p) => p;
req.e = () => Promise.resolve(req); req.bind = (fn) => fn; req.g = w;

// ---- the route table, straight from the client ------------------------------
const routes = req('sR');
log('=== route tables ===');
log('x8.MOBILE_CODE_URL     :', routes.x8 && routes.x8.MOBILE_CODE_URL);
log('x8.MOBILE_CODE_URL_V2  :', routes.x8 && routes.x8.MOBILE_CODE_URL_V2);
log('P0.SEND_MOBILE_CODE    :', routes.P0 && routes.P0.SEND_MOBILE_CODE);
log('oO.SEND_MOBILE_CODE    :', routes.oO && routes.oO.SEND_MOBILE_CODE);

// ---- the login service -----------------------------------------------------
const Login = req('J0h').A;
log('\n=== J0h.A ===', typeof Login, Login && Login.name, 'arity', Login && Login.length);

const out = [];
const fakeRequest = (cfg) => {
  log('\n[REQUEST]', cfg.method, cfg.url);
  log('  data  :', typeof cfg.data === 'string' ? cfg.data : JSON.stringify(cfg.data));
  if (cfg.params) log('  params:', JSON.stringify(cfg.params));
  out.push(cfg);
  return Promise.resolve({ message: 'success', data: { error_code: 0 } });
};

try {
  const svc = new Login({ request: fakeRequest });
  log('service keys:', Object.keys(svc).join(','));
  for (const name of Object.keys(svc)) {
    if (typeof svc[name] === 'function' && /send|code/i.test(name)) {
      log('\n--- calling', name, '---');
      const res = await svc[name]({ mobile: MOBILE, type: 7 });
      log('  ->', JSON.stringify(res));
    }
  }
} catch (e) {
  log('service FAILED:', e && e.message);
  log('  stack:', e && e.stack && e.stack.split('\n').slice(0, 4).join(' | '));
}

fs.writeFileSync(LOG, lines.join('\n') + '\n', 'utf8');
log('\nlog:', LOG);
