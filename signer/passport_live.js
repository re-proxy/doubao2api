// A complete-enough rspack require, then call the SDK's sendCode for real.
//
// Previous attempts failed for two different reasons, both fixable:
//   1. r.d(exports, {}, defs) -> defs is the THIRD argument (fixed earlier).
//   2. `MF` read as undefined because the module's exports are getters over
//      closure state that only exists after the module factory has run with a
//      fully-featured `require` (e, d, r, n, o, t, u, g, and dynamic-chunk `e`).
//
// This builds all of those, instantiates the passport service class, calls
// sendCode(mobile), and captures the outgoing request instead of sending it.

const fs = require('fs');
const path = require('path');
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
  if (!w.crypto.randomUUID) {
    w.crypto.randomUUID = () =>
      'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, (c) => {
        const r = (Math.random() * 16) | 0;
        return (c === 'x' ? r : (r & 0x3) | 0x8).toString(16);
      });
  }
  // capture every outbound request
  w.__captured = [];
  const captured = w.__captured;
  class FakeXHR {
    constructor() {
      this.headers = {}; this.readyState = 0; this.status = 200;
      this.response = '{"message":"success","data":{"error_code":0}}';
      this.responseText = this.response;
    }
    open(m, u) { this._m = m; this._u = u; this.readyState = 1; }
    setRequestHeader(k, v) { this.headers[k] = v; }
    getAllResponseHeaders() { return 'content-type: application/json\r\n'; }
    getResponseHeader() { return 'application/json'; }
    send(b) {
      captured.push({ via: 'xhr', method: this._m, url: this._u,
                      headers: { ...this.headers }, body: String(b) });
      this.readyState = 4; this.status = 200;
      if (this.onreadystatechange) this.onreadystatechange();
      if (this.onload) this.onload();
    }
    abort() {}
    addEventListener() {}
    removeEventListener() {}
  }
  w.XMLHttpRequest = FakeXHR;
  w.fetch = async (input, init = {}) => {
    captured.push({ via: 'fetch', url: String((input && input.url) || input),
                    method: init.method || 'GET',
                    headers: init.headers || {}, body: String(init.body || '') });
    const payload = '{"message":"success","data":{"error_code":0}}';
    return {
      ok: true, status: 200,
      headers: { get: () => 'application/json' },
      json: async () => JSON.parse(payload),
      text: async () => payload,
      clone() { return this; },
    };
  };
  return w;
}

function buildRequire(w) {
  const registry = w.rspackChunkapp_flow_desktop_framework;
  let moduleMap = null;
  for (const entry of registry) {
    if (Array.isArray(entry) && entry.length >= 2 && typeof entry[1] === 'object') {
      moduleMap = entry[1];
      break;
    }
  }
  if (!moduleMap) throw new Error('no module map in chunk registry');

  const cache = {};
  const assign = (exports, def, asValue) => {
    if (!def || typeof def !== 'object') return;
    for (const k of Object.keys(def)) {
      if (Object.prototype.hasOwnProperty.call(exports, k)) continue;
      const g = def[k];
      // This bundle's rspack calls r.d(exports, {}, values) with three arguments,
      // and those values are plain objects *and* real functions like
      // `MF:(e,t)=>{...}`. Treating them as getters called MF() with no arguments
      // and produced undefined — that was the whole problem.
      if (asValue || typeof g !== 'function') {
        Object.defineProperty(exports, k,
          { enumerable: true, value: g, writable: true, configurable: true });
      } else {
        Object.defineProperty(exports, k, { enumerable: true, get: g });
      }
    }
  };

  const req = (id) => {
    if (cache[id]) return cache[id].exports;
    const factory = moduleMap[id];
    if (typeof factory !== 'function') throw new Error('no module ' + id);
    const mod = { id, exports: {}, loaded: false };
    cache[id] = mod;
    factory(mod, mod.exports, req);
    mod.loaded = true;
    return mod.exports;
  };

  // webpack/rspack runtime helpers
  req.d = (exports, a, b) => assign(exports, b || a, Boolean(b));
  req.r = (exports) => {
    if (typeof Symbol !== 'undefined' && Symbol.toStringTag) {
      Object.defineProperty(exports, Symbol.toStringTag, { value: 'Module' });
    }
    Object.defineProperty(exports, '__esModule', { value: true });
  };
  req.n = (m) => {
    const get = m && m.__esModule ? () => m.default : () => m;
    get.a = get;
    return get;
  };
  req.o = (o, k) => Object.prototype.hasOwnProperty.call(o, k);
  req.t = (v) => v;                       // value copy for ESM re-export
  req.u = (p) => p;                       // chunk filename
  req.e = () => Promise.resolve();        // dynamic import: nothing to load
  req.bind = (fn) => fn;
  req.g = w;
  req.p = '';
  req.nc = undefined;
  req.k = undefined;
  req.m = moduleMap;
  req.c = cache;
  return { req, moduleMap, ids: Object.keys(moduleMap) };
}

function main() {
  const w = makeWindow();
  w.eval(fs.readFileSync(CHUNK, 'utf8'));
  const { req, ids } = buildRequire(w);
  console.log('modules:', ids.join(','), '\n');

  // 1. the obfuscation helper: call MF directly
  try {
    const helpers = req('lO');
    const mf = helpers.MF;
    console.log('lO.MF type:', typeof mf);
    if (typeof mf === 'function') {
      const body = mf({ mobile: MOBILE, type: 7 }, ['mobile', 'type']);
      console.log('MF(body) ->', JSON.stringify(body));
    }
  } catch (e) {
    console.log('lO failed:', e.message);
  }

  // 2. the passport service class in module e1
  let Ctor = null;
  try {
    const mod = req('e1');
    const keys = Object.keys(mod);
    console.log('\ne1 exports:', keys.join(','));
    for (const k of keys) {
      const v = mod[k];
      if (typeof v === 'function') {
        console.log(`  ${k}: function ${v.name || '(anon)'} arity=${v.length}`);
        if (!Ctor) Ctor = v;
      } else {
        console.log(`  ${k}: ${typeof v}`);
      }
    }
  } catch (e) {
    console.log('e1 failed:', e.message);
  }

  if (Ctor) {
    try {
      const sdk = new Ctor({
        aid: '497858',
        host: 'https://www.doubao.com',
        baseURL: 'https://www.doubao.com',
        generalParams: { aid: '497858', device_platform: 'web' },
        enableExternalSecondVerify: true,
        enableMultiSids: true,
        extendedFields: false,
        browserInfo: { useBitReport: false },
      });
      console.log('\nconstructed ok. members:', Object.keys(sdk).join(','));
      const target = sdk.aff || sdk.mobile || sdk;
      for (const name of ['sendCode', 'smsLogin', 'notLoginSendCode']) {
        if (typeof target[name] === 'function') {
          console.log(`calling ${name}(${MOBILE}) …`);
          Promise.resolve(target[name](MOBILE)).then(
            (r) => console.log(`  ${name} resolved:`, JSON.stringify(r).slice(0, 200)),
            (e) => console.log(`  ${name} rejected:`, e && e.message));
        }
      }
    } catch (e) {
      console.log('construct failed:', e.message);
    }
  }

  setTimeout(() => {
    console.log('\n=== captured requests:', w.__captured.length, '===');
    for (const c of w.__captured) {
      console.log('\n' + c.via.toUpperCase(), c.method, c.url);
      console.log('  headers:', JSON.stringify(c.headers));
      console.log('  body   :', c.body);
    }
  }, 800);
}

main();
