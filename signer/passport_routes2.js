// Read the route tables straight out of the client's passport module.
//
// Earlier attempt got empty exports because rspack calls
//     r.d(exports, {}, { KF: () => ..., P0: () => ... })
// i.e. the definition map is the THIRD argument. Handle both shapes, then print
// P0.SEND_MOBILE_CODE / oO.SEND_MOBILE_CODE — the authoritative paths, no guessing.

const fs = require('fs');
const { JSDOM } = require('jsdom');

const CHUNK = process.env.DOUBAO_PASSPORT_CHUNK
  || 'F:/Doubao_sandbox/recon/bizpak/e00092_94.js';

function makeWindow() {
  const dom = new JSDOM('<!doctype html><html><body></body></html>', {
    url: 'https://www.doubao.com/chat/',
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

function main() {
  const w = makeWindow();
  w.eval(fs.readFileSync(CHUNK, 'utf8'));

  const registry = w.rspackChunkapp_flow_desktop_framework;
  let moduleMap = null;
  for (const entry of registry) {
    if (Array.isArray(entry) && entry.length >= 2 && typeof entry[1] === 'object') {
      moduleMap = entry[1];
      break;
    }
  }

  const cache = {};
  const defineAll = (exports, definition) => {
    if (!definition || typeof definition !== 'object') return;
    for (const key of Object.keys(definition)) {
      if (Object.prototype.hasOwnProperty.call(exports, key)) continue;
      const getter = definition[key];
      if (typeof getter === 'function') {
        Object.defineProperty(exports, key, { enumerable: true, get: getter });
      } else {
        // rspack also uses r.d(exports, {}, valuesObject) with plain values
        Object.defineProperty(exports, key, {
          enumerable: true, value: getter, writable: true, configurable: true,
        });
      }
    }
  };

  const req = (id) => {
    if (cache[id]) return cache[id].exports;
    const factory = moduleMap[id];
    if (typeof factory !== 'function') throw new Error(`no module ${id}`);
    const module = { exports: {} };
    cache[id] = module;
    factory(module, module.exports, req);
    return module.exports;
  };
  // rspack helper: d(exports, definitionOrEmpty, definition?) — third arg wins
  req.d = (exports, a, b) => { defineAll(exports, b || a); };
  req.r = (exports) => {
    Object.defineProperty(exports, '__esModule', { value: true });
  };
  req.n = (m) => (m && m.__esModule ? m.default : m);
  req.o = (o, k) => Object.prototype.hasOwnProperty.call(o, k);

  const routes = req('sR');
  console.log('sR export keys:', Object.keys(routes).join(',') || '(none)');

  for (const table of ['P0', 'oO', 'x8', 'R0', 'PL', 'om', 'r8']) {
    const t = routes[table];
    if (!t || typeof t !== 'object') continue;
    console.log(`\n[${table}] ${Object.keys(t).length} entries`);
    for (const key of ['SEND_MOBILE_CODE', 'SMS_LOGIN', 'CHECK_MOBILE_CODE',
                       'VERIFY_MOBILE_CODE']) {
      if (t[key]) console.log(`   ${key} = ${t[key]}`);
    }
  }

  // also list the unnamed table (the `s` object at the top of the factory)
  const fn = String(moduleMap.sR);
  const m = fn.match(/let n="([^"]+)",i="([^"]+)",o="([^"]+)"/);
  if (m) console.log('\nbases: n=%s  i=%s  o=%s', m[1], m[2], m[3]);
  return 0;
}

process.exitCode = main();
