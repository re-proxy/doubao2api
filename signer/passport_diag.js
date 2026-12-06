// Diagnose why the module exports come back empty.
//
// `sR exports:` printed nothing, so the factories ran but defined no getters —
// meaning they received a different module-require object than the one we built,
// or they populate `exports` only via a path we did not take.
//
// Print the factory's arity and whether it references `r.d`, and try calling it
// with a proxy that records every property access.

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

  const id = 'sR';
  const factory = moduleMap[id];
  console.log('factory type:', typeof factory, '| arity:', factory.length);
  const src = String(factory);
  console.log('factory head:', src.slice(0, 220));
  console.log('mentions r.d:', src.includes('.d('), '| r.r:', src.includes('.r('));

  // instrumented require
  const seen = [];
  const req = new Proxy(function () {}, {
    get(_t, prop) {
      seen.push(String(prop));
      if (prop === 'd') {
        return (exports, definition) => {
          seen.push('d:called:' + Object.keys(definition).length);
          for (const key in definition) {
            Object.defineProperty(exports, key, { enumerable: true, get: definition[key] });
          }
        };
      }
      if (prop === 'r') {
        return () => seen.push('r:called');
      }
      if (prop === 'n') {
        return (m) => (m && m.__esModule ? m.default : m);
      }
      if (prop === 'o') {
        return (o, k) => Object.prototype.hasOwnProperty.call(o, k);
      }
      return () => { throw new Error(`module ${String(prop)} not in chunk`); };
    },
    apply() { throw new Error('unexpected call'); },
  });

  const module = { exports: {} };
  try {
    factory(module, module.exports, req);
    console.log('\nfactory ok. export keys:', Object.keys(module.exports).join(',') || '(none)');
  } catch (e) {
    console.log('\nfactory threw:', e.message);
  }
  console.log('require accesses:', seen.slice(0, 20).join(', '));
  return 0;
}

process.exitCode = main();
