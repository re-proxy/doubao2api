// Instrumented runner: load the passport SDK and log EVERY step.
//
// The user's point: stop inferring, execute it under control and log where it
// breaks. So this script:
//   * logs each module factory as it runs, with failures and stack traces
//   * wraps every plugin class's init() in try/catch and reports what it attached
//   * instruments axios at the lowest level (url, params, headers, body)
//   * never swallows an exception: everything lands in a log file
//
// Output goes to signer/passport_run.log so nothing is lost to console truncation.

const fs = require('fs');
const path = require('path');
const { JSDOM } = require('jsdom');

const ROOT = 'F:/Doubao_sandbox/doubao2api-client';
const CHUNK = 'F:/Doubao_sandbox/recon/bizpak/e00092_94.js';
const SDK = path.join(ROOT, 'signer/vendor/webmssdk.js');
const LOG = path.join(ROOT, 'signer/passport_run.log');
const MOBILE = process.env.DOUBAO_MOBILE || '13800000000';

const lines = [];
function log(...args) {
  const text = args
    .map((a) => (typeof a === 'string' ? a : (() => {
      try { return JSON.stringify(a); } catch { return String(a); }
    })()))
    .join(' ');
  lines.push(text);
  console.log(text);
}
function flush() {
  try { fs.writeFileSync(LOG, lines.join('\n') + '\n', 'utf8'); } catch {}
}

process.on('uncaughtException', (e) => {
  log('!! uncaughtException:', e && e.message);
  log('   stack:', e && e.stack && e.stack.split('\n').slice(0, 4).join(' | '));
});
process.on('unhandledRejection', (r) => {
  const msg = r && (r.message || r);
  log('!! unhandledRejection:', typeof msg === 'string' ? msg : JSON.stringify(msg));
  if (r && r.stack) log('   stack:', r.stack.split('\n').slice(0, 4).join(' | '));
});

// ---------------------------------------------------------------------------
log('=== 1. environment ===');
log('node', process.version);
log('chunk', CHUNK, fs.existsSync(CHUNK) ? fs.statSync(CHUNK).size + ' bytes' : 'MISSING');
log('mssdk', SDK, fs.existsSync(SDK) ? fs.statSync(SDK).size + ' bytes' : 'MISSING');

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

// --- capture at the lowest level -------------------------------------------
const captured = [];
w.__captured = captured;

class XHR {
  constructor() { this.headers = {}; this.readyState = 0; this.status = 200; }
  open(m, u) { this._m = m; this._u = u; this.readyState = 1; log('   [XHR.open]', m, u); }
  setRequestHeader(k, v) { this.headers[k] = v; }
  getAllResponseHeaders() { return 'content-type: application/json\r\n'; }
  getResponseHeader() { return 'application/json'; }
  send(b) {
    log('   [XHR.send]', this._u, '| body:', String(b).slice(0, 400));
    captured.push({ via: 'XHR', method: this._m, url: this._u,
                    headers: { ...this.headers }, body: String(b) });
    this.readyState = 4;
    this.response = '{"message":"success","data":{"error_code":0}}';
    this.responseText = this.response;
    if (this.onreadystatechange) this.onreadystatechange();
    if (this.onload) this.onload();
  }
  abort() {}
  addEventListener() {}
  removeEventListener() {}
}
w.XMLHttpRequest = XHR;
w.fetch = async (input, init = {}) => {
  const url = String((input && input.url) || input);
  log('   [fetch]', init.method || 'GET', url, '| body:', String(init.body || '').slice(0, 300));
  captured.push({ via: 'fetch', method: init.method || 'GET', url,
                  headers: init.headers || {}, body: String(init.body || '') });
  return { ok: true, status: 200,
           headers: { get: () => 'application/json' },
           json: async () => ({ message: 'success', data: { error_code: 0 } }),
           text: async () => '{"message":"success","data":{"error_code":0}}',
           clone() { return this; } };
};

// --- axios shim that logs everything ---------------------------------------
function makeAxios() {
  const interceptors = { request: { use: () => {} }, response: { use: () => {} } };
  const record = (method) => async (url, data, cfg) => {
    log('   [axios.' + method + ']', url);
    log('     params :', (cfg && cfg.params) || {});
    log('     headers:', (cfg && cfg.headers) || {});
    log('     data   :', typeof data === 'string' ? data : JSON.stringify(data));
    captured.push({ via: 'axios.' + method, method: method.toUpperCase(), url,
                    headers: (cfg && cfg.headers) || {},
                    params: (cfg && cfg.params) || undefined, data });
    return { data: { message: 'success', data: { error_code: 0 } }, status: 200, headers: {} };
  };
  const instance = {
    interceptors,
    get: record('get'), post: record('post'), put: record('put'),
    request: async (cfg = {}) => {
      log('   [axios.request]', (cfg.method || 'get').toUpperCase(), cfg.url);
      log('     params :', cfg.params || {});
      log('     headers:', cfg.headers || {});
      log('     data   :', typeof cfg.data === 'string' ? cfg.data : JSON.stringify(cfg.data));
      captured.push({ via: 'axios.request', method: (cfg.method || 'get').toUpperCase(),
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

// ---------------------------------------------------------------------------
log('\n=== 2. load mssdk ===');
try {
  w.eval(fs.readFileSync(SDK, 'utf8'));
  log('byted_acrawler:', w.byted_acrawler ? Object.keys(w.byted_acrawler).join(',') : 'MISSING');
} catch (e) {
  log('mssdk eval FAILED:', e && e.message);
}

log('\n=== 3. load passport chunk ===');
try {
  w.eval(fs.readFileSync(CHUNK, 'utf8'));
  log('chunk registry present:', Boolean(w.rspackChunkapp_flow_desktop_framework));
} catch (e) {
  log('chunk eval FAILED:', e && e.message);
}

log('\n=== 4. build require ===');
const registry = w.rspackChunkapp_flow_desktop_framework || [];
let moduleMap = null;
for (const entry of registry) {
  if (Array.isArray(entry) && entry.length >= 2 && typeof entry[1] === 'object') {
    moduleMap = entry[1];
    break;
  }
}
if (!moduleMap) { log('no module map'); flush(); process.exit(1); }
const ids = Object.keys(moduleMap);
log('module ids:', ids.join(','));

const cache = {};
const values = {};
const req = (id) => {
  if (values[id]) return values[id];
  if (cache[id]) return cache[id].exports;
  const factory = moduleMap[id];
  if (typeof factory !== 'function') throw new Error('no module ' + id);
  const mod = { id, exports: {} };
  cache[id] = mod;
  factory(mod, mod.exports, req);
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
req.e = (key) => { log('   [dynamic import]', key, '(stubbed)'); return Promise.resolve(req); };
req.bind = (fn) => fn;
req.g = w;
const ax = makeAxios();
values.ZZp = { A: ax, default: ax, ...ax };

log('\n=== 5. obfuscation self-check ===');
try {
  const h = req('lO');
  log('MF:', JSON.stringify(h.MF({ mobile: MOBILE, type: 7 }, ['mobile', 'type'])));
} catch (e) {
  log('MF FAILED:', e && e.message);
}

log('\n=== 6. locate the SDK class ===');
let Ctor = null;
for (const id of ['SVJ', 'e1', 'QV', 'J0h']) {
  try {
    const mod = req(id);
    const names = Object.keys(mod);
    log('  module', id, '->', names.join(','));
    for (const n of names) {
      const v = mod[n];
      log('    ', n, ':', typeof v, typeof v === 'function' ? '(arity ' + v.length + ')' : '');
      if (typeof v === 'function' && !Ctor) Ctor = v;
    }
  } catch (e) {
    log('  module', id, 'FAILED:', e && e.message);
    log('    stack:', e && e.stack && e.stack.split('\n').slice(0, 3).join(' | '));
  }
}

log('\n=== 7. construct ===');
if (!Ctor) {
  log('no constructor found');
} else {
  const config = {
    aid: 497858,
    appKey: '2094abfccfaeaffd24c622475fba10',
    host: 'https://www.doubao.com',
    browserInfo: { useBitReport: false },
    extendedFields: false,
    generalParams: { device_platform: 'web' },
    // 客户端启动时提供：getGeneralSDKParams: async () => ({did, device_id, iid})
    getGeneralParams: async () => ({
      did: '7652757917228200566',
      device_id: '7652757917228200566',
      iid: '7652757917228200566',
      device_platform: 'web',
    }),
    // 风控配置服务需要 device id，否则 did=0&iid=0 拿不到配置
    deviceId: '7652757917228200566',
    iid: '7652757917228200566',
    did: '7652757917228200566',
    enableExternalSecondVerify: false,
    enableMultiSids: true,
  };
  const before = new Set(Object.keys(config));
  let sdk = null;
  try {
    sdk = new Ctor(config);
    log('constructed ok');
  } catch (e) {
    log('constructor THREW:', e && e.message);
    log('  stack:', e && e.stack && e.stack.split('\n').slice(0, 5).join(' | '));
  }
  if (sdk) log('instance keys:', Object.keys(sdk).join(','));
  const after = Object.keys(config).filter((k) => !before.has(k));
  log('config gained:', after.join(',') || '(nothing)');

  // look for the services anywhere
  const holders = [['instance', sdk], ['config', config]];
  for (const [label, obj] of holders) {
    if (!obj) continue;
    for (const key of ['password', 'login', 'affLogin', 'mobile', 'notLogin']) {
      const svc = obj[key];
      if (svc && typeof svc === 'object') {
        log(`  ${label}.${key} ->`, Object.keys(svc).join(',').slice(0, 200));
      }
    }
  }
}

setTimeout(() => {
  log('\n=== 8. captured requests:', captured.length, '===');
  captured.forEach((c, i) => {
    log(` [${i}]`, c.via, c.method || '', c.url || '');
    if (c.params) log('     params :', JSON.stringify(c.params).slice(0, 400));
    if (c.headers) log('     headers:', JSON.stringify(c.headers).slice(0, 300));
    if (c.data !== undefined) {
      log('     data   :', typeof c.data === 'string' ? c.data.slice(0, 400) : JSON.stringify(c.data).slice(0, 400));
    }
  });
  flush();
  log('\nlog written to:', LOG);
}, 1200);
