// Try to load the client's passport chunk in jsdom and reach sendCode().
//
// e00092_94.js (217 KB) carries SEND_MOBILE_CODE + WebInterfaceSdk + encryptParams,
// so it is the whole passport SDK, not a fragment. If jsdom can execute it, the
// SDK will build the encrypted body for us and we never have to guess the wire
// format again.
//
// Reports how far it gets: parsed -> globals found -> WebInterfaceSdk constructible.

const fs = require('fs');
const path = require('path');
const { JSDOM } = require('jsdom');

const CHUNK = process.env.DOUBAO_PASSPORT_CHUNK
  || 'F:/Doubao_sandbox/recon/bizpak/e00092_94.js';

function main() {
  const code = fs.readFileSync(CHUNK, 'utf8');
  console.log(`chunk: ${path.basename(CHUNK)}  ${code.length} bytes`);

  // what does the bundle expect to attach itself to?
  const selfMatch = code.match(/\(self\["([^"\]]+)"\]/);
  const webpackMatch = code.match(/\(self\.(\w+)\s*\|\|=/);
  console.log('self chunk key :', selfMatch ? selfMatch[1] : '(not a chunk push)');
  console.log('webpack global :', webpackMatch ? webpackMatch[1] : '(none)');

  const dom = new JSDOM('<!doctype html><html><body></body></html>', {
    url: 'https://www.doubao.com/chat/',
    referrer: 'https://www.doubao.com/',
    runScripts: 'outside-only',
    pretendToBeVisual: true,
  });
  const w = dom.window;

  // minimal shims the bundle may probe for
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

  try {
    w.eval(code);
    console.log('eval: ok');
  } catch (e) {
    console.log('eval FAILED:', e && e.message);
    // still report what did get defined
  }

  const keys = Object.keys(w).filter((k) =>
    /passport|Passport|sdk|SDK|webpack|chunk/i.test(k)
  );
  console.log('window globals (filtered):', keys.slice(0, 12));

  // webpack chunk registries
  for (const name of Object.keys(w)) {
    const v = w[name];
    if (Array.isArray(v) && v.length === 0) {
      console.log(`  global array (chunk registry?): ${name}`);
    }
  }

  // does the chunk expose a module map we can call?
  const probeNames = ['__webpack_require__', 'webpackChunkLarkletOffice',
                      'webpackChunk_flow_web'];
  for (const n of probeNames) {
    if (w[n]) console.log(`  found ${n}`);
  }
  console.log('\ndone');
}

main();
