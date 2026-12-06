"""Let the client's own passport SDK send the request.

Everything else has been reconstruction. The chunk evaluates under jsdom, exposes
its module registry, and defines the real `sendCode` + the real `MF`. Rather than
keep guessing whether mix_mode is "1" or 1, whether type is obfuscated, or which
headers are attached, drive the SDK itself and read what it produced.

Strategy: patch XMLHttpRequest/fetch inside the window to capture the outgoing
request instead of sending it, then print url, headers and body verbatim.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SIGNER = ROOT / "signer"
JS = SIGNER / "passport_capture.js"

JS_CODE = r"""
const fs = require('fs');
const { JSDOM } = require('jsdom');

const CHUNK = process.env.DOUBAO_PASSPORT_CHUNK
  || 'F:/Doubao_sandbox/recon/bizpak/e00092_94.js';
const MOBILE = process.env.DOUBAO_MOBILE || '13800000000';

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

// --- capture outgoing traffic ------------------------------------------------
const captured = [];
class FakeXHR {
  constructor() {
    this.headers = {};
    this.readyState = 0;
    this.status = 200;
    this.response = '{}';
    this.responseText = '{}';
    this.onreadystatechange = null;
    this.onload = null;
    this.onerror = null;
    this._url = '';
  }
  open(method, url) { this._method = method; this._url = url; this.readyState = 1; }
  setRequestHeader(k, v) { this.headers[k] = v; }
  getAllResponseHeaders() { return ''; }
  send(body) {
    captured.push({ via: 'xhr', method: this._method, url: this._url,
                    headers: { ...this.headers }, body: String(body) });
    this.readyState = 4;
    if (this.onreadystatechange) this.onreadystatechange();
    if (this.onload) this.onload();
  }
  abort() {}
  addEventListener() {}
}
w.XMLHttpRequest = FakeXHR;
w.FormData = w.FormData || class FormData {};

const realFetch = w.fetch;
w.fetch = async (input, init = {}) => {
  captured.push({ via: 'fetch', url: String(input && input.url || input),
                  method: (init.method || 'GET'),
                  headers: init.headers || {}, body: String(init.body || '') });
  return {
    ok: true, status: 200,
    headers: { get: () => 'application/json' },
    json: async () => ({ message: 'success', data: {} }),
    text: async () => '{"message":"success","data":{}}',
    clone() { return this; },
  };
};

w.eval(fs.readFileSync(CHUNK, 'utf8'));

const registry = w.rspackChunkapp_flow_desktop_framework;
let moduleMap = null;
for (const e of registry) {
  if (Array.isArray(e) && e.length >= 2 && typeof e[1] === 'object') { moduleMap = e[1]; break; }
}

const cache = {};
const defineAll = (exports, def) => {
  if (!def || typeof def !== 'object') return;
  for (const k of Object.keys(def)) {
    if (Object.prototype.hasOwnProperty.call(exports, k)) continue;
    const g = def[k];
    Object.defineProperty(exports, k,
      typeof g === 'function'
        ? { enumerable: true, get: g }
        : { enumerable: true, value: g, writable: true, configurable: true });
  }
};
const req = (id) => {
  if (cache[id]) return cache[id].exports;
  const f = moduleMap[id];
  if (typeof f !== 'function') throw new Error('no module ' + id);
  const m = { exports: {} }; cache[id] = m;
  f(m, m.exports, req); return m.exports;
};
req.d = (exports, a, b) => defineAll(exports, b || a);
req.r = (x) => { Object.defineProperty(x, '__esModule', { value: true }); };
req.n = (m) => (m && m.__esModule ? m.default : m);
req.o = (o, k) => Object.prototype.hasOwnProperty.call(o, k);
// stub the module loader the SDK uses to fetch its own chunks
req.e = () => Promise.resolve(req);
req.bind = () => req;

// 1. call MF directly and show the body it builds
const helpers = req('lO');
const mf = helpers.MF;
if (typeof mf === 'function') {
  const body = mf({ mobile: MOBILE, type: 7 }, ['mobile', 'type']);
  console.log('MF ->', JSON.stringify(body));
} else {
  console.log('MF not callable:', typeof mf);
}

// 2. try to instantiate the SDK class (module e1 / QV)
for (const id of ['e1', 'QV']) {
  try {
    const mod = req(id);
    const keys = Object.keys(mod);
    console.log('module', id, 'exports:', keys.join(','));
    const Ctor = mod.default || mod.A || mod.WebInterfaceSdk;
    if (typeof Ctor === 'function') {
      console.log('  constructing', id, '…');
      const sdk = new Ctor({ aid: '497858', host: 'https://www.doubao.com',
                             aid_: 497858 });
      console.log('  sdk methods:', Object.keys(sdk).slice(0, 20).join(','));
      if (typeof sdk.request === 'function') {
        sdk.request({ url: '/passport/web/send_code/', method: 'POST',
                      data: { mobile: MOBILE, type: 7 } });
      }
    }
  } catch (e) {
    console.log('module', id, 'failed:', e.message);
  }
}

setTimeout(() => {
  console.log('\ncaptured requests:', captured.length);
  for (const c of captured) {
    console.log('\n---', c.via, c.method, c.url);
    console.log('headers:', JSON.stringify(c.headers));
    console.log('body   :', c.body);
  }
}, 500);
"""


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mobile", default="13800000000")
    args = ap.parse_args()
    JS.write_text(JS_CODE, encoding="utf-8")
    import os
    env = dict(os.environ, DOUBAO_MOBILE=args.mobile)
    res = subprocess.run(["node", str(JS)], cwd=str(SIGNER),
                         capture_output=True, text=True, timeout=180, env=env)
    print(res.stdout[-4000:])
    if res.stderr.strip():
        print("stderr:", res.stderr[-1500:])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
