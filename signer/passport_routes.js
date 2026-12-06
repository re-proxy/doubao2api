// Dump every route table in the passport module.
//
// The factory starts with:
//     let n="/passport/web", i="/passport/mobile", o="/passport/aff/web",
//         s={SEND_MOBILE_CODE:`${n}/send_code/`, ...}
// so there are (at least) three tables and I had been reading the wrong one.
// `r.d(t,{},...)` is called with an *empty* second argument here, so the export
// map is passed some other way — instead of fighting the module system, evaluate
// the factory and read the returned/assigned tables directly.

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

  const factory = moduleMap.sR;
  const src = String(factory);
  console.log('=== sR factory source (first 1400 chars) ===\n');
  console.log(src.slice(0, 1400));

  // Capture every object literal that is handed to r.d as its export map by
  // intercepting r.d and printing the keys — even when the getter map is empty,
  // the *third* argument in this build carries the table.
  console.log('\n=== intercepting r.d calls ===');
  const calls = [];
  const req = (id) => { throw new Error(`unexpected require(${id})`); };
  req.d = (...args) => {
    calls.push(args.map((a) => {
      if (a && typeof a === 'object') return Object.keys(a).join('|') || '(empty)';
      return typeof a;
    }));
    // emulate: define the getters if provided
    const [exports, definition] = args;
    if (exports && definition && typeof definition === 'object') {
      for (const k in definition) {
        try { Object.defineProperty(exports, k, { enumerable: true, get: definition[k] }); } catch {}
      }
    }
  };
  req.r = () => {};
  req.n = (m) => m;
  req.o = () => true;

  const module = { exports: {} };
  try {
    factory(module, module.exports, req);
  } catch (e) {
    console.log('factory error:', e.message);
  }
  console.log('r.d call shapes:', JSON.stringify(calls, null, 2).slice(0, 1200));
  return 0;
}

process.exitCode = main();
