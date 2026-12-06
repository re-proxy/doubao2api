// Let the web page's own security glue sign passport requests.
//
// The client's passport code checks window._SdkGlueInit first and hands it the list
// of paths to sign:
//     t._SdkGlueInit({ bdms: { paths: [...r8, ...P0, ...x8, "/passport/"], boe } })
// sdk-glue then loads bdms (1.0.1.20) which actually signs. Hand-rolling the HMAC
// produced a request the server rejects, so use the real thing.
//
// This script:
//   1. loads webmssdk + sdk-glue in jsdom
//   2. calls _SdkGlueInit with the passport paths
//   3. waits for bdms to load
//   4. calls _SdkGlueInit-provided signing (bdms.requestInterceptor or frontierSign)
//      for a passport path and prints the headers it produces

const fs = require('fs');
const path = require('path');
const { JSDOM } = require('jsdom');

const ROOT = 'F:/Doubao_sandbox/doubao2api-client';
const VENDOR = path.join(ROOT, 'signer/vendor');

const dom = new JSDOM('<!doctype html><html><body></body></html>', {
  url: 'https://www.doubao.com/chat/',
  referrer: 'https://www.doubao.com/',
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

// the page fetches its own chunks; serve them from disk when asked
const FILES = {
  'webmssdk.es5.js': 'web-webmssdk.es5.js',
  'sdk-glue.js': 'web-sdk-glue.js',
};

// minimal XHR that satisfies both the cloud-initialiser and any config fetch
const requests = [];
w.XMLHttpRequest = class {
  constructor() { this.headers = {}; this.readyState = 0; this.status = 200; }
  open(m, u) { this._m = m; this._u = u; this.readyState = 1; }
  setRequestHeader(k, v) { this.headers[k] = v; }
  getAllResponseHeaders() { return 'content-type: application/json\r\n'; }
  getResponseHeader() { return 'application/json'; }
  send(b) {
    requests.push({ method: this._m, url: this._u, body: String(b || '') });
    this.readyState = 4; this.status = 200;
    this.response = '{"message":"success","data":{}}';
    this.responseText = this.response;
    if (this.onreadystatechange) this.onreadystatechange();
    if (this.onload) this.onload();
  }
  abort() {}
  addEventListener() {}
};
w.fetch = async (input) => {
  const url = String((input && input.url) || input);
  requests.push({ method: 'GET', url, body: '' });
  return { ok: true, status: 200,
           headers: { get: () => 'application/javascript' },
           text: async () => '', json: async () => ({}),
           clone() { return this; } };
};

function load(name) {
  const file = path.join(VENDOR, FILES[name] || name);
  if (!fs.existsSync(file)) {
    console.log('missing vendor file:', file);
    return false;
  }
  try {
    w.eval(fs.readFileSync(file, 'utf8'));
    console.log('loaded', name, fs.statSync(file).size, 'bytes');
    return true;
  } catch (e) {
    console.log('eval failed for', name, ':', e && e.message);
    return false;
  }
}

load('webmssdk.es5.js');
load('sdk-glue.js');
load('web-bdms.js');

console.log('_SdkGlueInit      :', typeof w._SdkGlueInit);
console.log('byted_acrawler    :', typeof w.byted_acrawler);
console.log('bdms              :', typeof w.bdms);
console.log('secsdk            :', typeof w.secsdk);
console.log('_sdkGlueVersionMap:', w._sdkGlueVersionMap);

const PATHS = [
  '/passport/send_activation_code/',
  '/passport/web/send_code/',
  '/passport/sso/send_activation_code/',
  '/passport/',
];

if (typeof w._SdkGlueInit === 'function') {
  try {
    w._SdkGlueInit({ bdms: { paths: PATHS, boe: false } });
    console.log('_SdkGlueInit called with', PATHS.length, 'paths');
  } catch (e) {
    console.log('_SdkGlueInit threw:', e && e.message);
  }
}

setTimeout(() => {
  console.log('\n--- after init ---');
  console.log('bdms:', w.bdms ? Object.keys(w.bdms) : 'absent');
  if (w.bdms) {
    for (const k of Object.keys(w.bdms)) {
      console.log('  bdms.' + k + ':', typeof w.bdms[k]);
    }
    // try signing a path
    for (const fn of ['frontierSign', 'sign', 'requestInterceptor']) {
      if (typeof w.bdms[fn] !== 'function') continue;
      try {
        const out = w.bdms[fn]({ 'X-MS-STUB': 'deadbeef', path: PATHS[0] });
        console.log('  bdms.' + fn + ' ->', JSON.stringify(out).slice(0, 300));
      } catch (e) {
        console.log('  bdms.' + fn + ' threw:', e && e.message);
      }
    }
  }
  console.log('\nrequests made during load:', requests.length);
  for (const r of requests.slice(0, 10)) {
    console.log('  ', r.method, r.url.slice(0, 120));
  }
}, 2500);
