// Drive the client's own passport SDK: call sendCode(mobile) and print the wire body.
//
// passport_load.js proved the chunk evaluates under jsdom and installs
// `rspackChunkapp_flow_desktop_framework` (a webpack/rspack chunk registry).
// That registry is the entry point: it hands us `__webpack_require__`, through
// which the passport service (class B in the bundle) can be constructed.
//
// The point is to capture the *request body the SDK builds* — that is the one
// thing repeated guessing could not recover, because encryptParams runs inside it.

const fs = require('fs');
const path = require('path');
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

function main() {
  const w = makeWindow();
  w.eval(fs.readFileSync(CHUNK, 'utf8'));

  const registry = w.rspackChunkapp_flow_desktop_framework;
  console.log('registry type:', Array.isArray(registry) ? 'array' : typeof registry);
  if (!Array.isArray(registry)) {
    console.log('cannot proceed without the chunk registry');
    return 1;
  }
  console.log('registry entries:', registry.length);
  console.log('first entry kind:', Array.isArray(registry[0]) ? 'chunk' : typeof registry[0]);

  // rspack chunk entries look like [chunkIds, modulesObject]
  let moduleMap = null;
  for (const entry of registry) {
    if (Array.isArray(entry) && entry.length >= 2 && typeof entry[1] === 'object') {
      moduleMap = entry[1];
      console.log('module ids:', Object.keys(moduleMap).length);
      break;
    }
  }
  if (!moduleMap) {
    console.log('no module map found');
    return 1;
  }

  const ids = Object.keys(moduleMap);
  console.log('sample ids:', ids.slice(0, 12).join(','));

  // a module signature: function(module, exports, require)
  const exporters = [];
  for (const id of ids) {
    const factory = moduleMap[id];
    if (typeof factory !== 'function') continue;
    const src = String(factory);
    if (src.includes('SEND_MOBILE_CODE') || src.includes('encryptParams')) {
      exporters.push({ id, hint: src.includes('SEND_MOBILE_CODE') ? 'routes' : 'encrypt' });
    }
  }
  console.log('modules mentioning our targets:', exporters.length);
  for (const e of exporters.slice(0, 10)) console.log(`  ${e.id}  ${e.hint}`);
  return 0;
}

process.exitCode = main();
