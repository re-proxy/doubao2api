// Call the client's real encrypt module and capture what it produces.
//
// Module ids found: mp (encrypt), lO (helpers), sR (routes), e1/QV (sdk classes).
// `lO.MF` is the `encryptParams` used by sendCode; `mp` is the underlying encrypt.
// Running them shows the exact wire body — no more guessing at `json_str`.

const fs = require('fs');
const { JSDOM } = require('jsdom');

const CHUNK = process.env.DOUBAO_PASSPORT_CHUNK
  || 'F:/Doubao_sandbox/recon/bizpak/e00092_94.js';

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
  return w;
}

function requireFrom(w) {
  const registry = w.rspackChunkapp_flow_desktop_framework;
  let moduleMap = null;
  for (const entry of registry) {
    if (Array.isArray(entry) && entry.length >= 2 && typeof entry[1] === 'object') {
      moduleMap = entry[1];
      break;
    }
  }
  const cache = {};

  // rspack/webpack module helpers the factories call on their `require` argument:
  //   d(exports, name, getters)  define getters
  //   r(exports)                 mark as ES module
  //   n(fn)                      default-export interop
  //   o(fn) / etc.               interop variants
  const req = (id) => {
    if (cache[id]) return cache[id].exports;
    const factory = moduleMap[id];
    if (typeof factory !== 'function') {
      throw new Error(`module ${id} not in this chunk`);
    }
    const module = { exports: {} };
    cache[id] = module;
    factory(module, module.exports, req);
    return module.exports;
  };

  req.d = (exports, definition) => {
    for (const key in definition) {
      if (Object.prototype.hasOwnProperty.call(definition, key) &&
          !Object.prototype.hasOwnProperty.call(exports, key)) {
        Object.defineProperty(exports, key, {
          enumerable: true,
          get: definition[key],
        });
      }
    }
  };
  req.r = (exports) => {
    if (typeof Symbol !== 'undefined' && Symbol.toStringTag) {
      Object.defineProperty(exports, Symbol.toStringTag, { value: 'Module' });
    }
    Object.defineProperty(exports, '__esModule', { value: true });
  };
  req.n = (m) => {
    const getter = m && m.__esModule ? () => m.default : () => m;
    req.d(getter, { a: getter });
    return getter;
  };
  req.o = (obj, key) => Object.prototype.hasOwnProperty.call(obj, key);
  return { req, ids: Object.keys(moduleMap) };
}

function main() {
  const w = makeWindow();
  w.eval(fs.readFileSync(CHUNK, 'utf8'));
  const { req, ids } = requireFrom(w);
  console.log('modules:', ids.join(','), '\n');

  // 1. the route table (sR) — confirm the aff path we derived by reading code
  try {
    const routes = req('sR');
    console.log('sR exports:', Object.keys(routes).join(','));
    const p0 = routes.P0 || {};
    console.log('P0.SEND_MOBILE_CODE =', p0.SEND_MOBILE_CODE);
    console.log('P0.SMS_LOGIN        =', p0.SMS_LOGIN);
    const oo = routes.oO || {};
    console.log('oO.SEND_MOBILE_CODE =', oo.SEND_MOBILE_CODE);
  } catch (e) {
    console.log('sR failed:', e.message);
  }

  // 2. the encryptParams helper (lO.MF)
  try {
    const helpers = req('lO');
    console.log('\nlO exports:', Object.keys(helpers).join(','));
    if (typeof helpers.MF === 'function') {
      const body = { mobile: '13800000000', type: 7 };
      let out;
      try {
        out = helpers.MF(body, ['mobile', 'type']);
      } catch (e) {
        out = `threw: ${e.message}`;
      }
      console.log('MF({mobile,type},[mobile,type]) =>');
      console.log(typeof out === 'string' ? out.slice(0, 400) : JSON.stringify(out, null, 2).slice(0, 700));
    } else {
      console.log('MF is not a function:', typeof helpers.MF);
    }
  } catch (e) {
    console.log('lO failed:', e.message);
  }

  // 3. the raw encrypt module (mp)
  try {
    const enc = req('mp');
    const keys = Object.keys(enc);
    console.log('\nmp exports:', keys.join(','));
    for (const k of keys) {
      console.log(`  ${k}: ${typeof enc[k]}`);
    }
  } catch (e) {
    console.log('mp failed:', e.message);
  }
  return 0;
}

process.exitCode = main();
