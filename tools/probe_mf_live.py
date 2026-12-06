"""Does the JSON path need a `sign`, or is 1003 really about the account?

Facts so far:
  * JSON body   -> 1003 手机号错误   (for every number, valid or malformed)
  * form body   -> 3052 error        (no useful description)

1003 for *malformed* input is the important detail: if the number were parsed at
all, "138abc00000" could not produce the same "手机号错误" as a well-formed one. So
1003 is raised before parsing — most likely because the server cannot decode the
body at all, and reports the one thing it knows it needs.

`encryptParams` is the missing layer. In the shipped build the base class defaults
to identity, but `createPassportSDK()` REPLACES it with the SDK's real one:

    let { WebInterfaceSdk: t, encryptParams: r } = await W();
    this.encryptParams = r;

So the real build encrypts/wraps the body. Earlier I read the identity default and
concluded there was no encryption — that was the mistake. This dumps the real
`encryptParams` by running module `lO`'s MF through the same jsdom harness, with the
third-argument export fix.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SIGNER = ROOT / "signer"
JS = SIGNER / "passport_mf.js"

JS_CODE = r"""
const fs = require('fs');
const { JSDOM } = require('jsdom');

const CHUNK = 'F:/Doubao_sandbox/recon/bizpak/e00092_94.js';
const dom = new JSDOM('<!doctype html><html><body></body></html>', {
  url: 'https://www.doubao.com/chat/',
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

const helpers = req('lO');
console.log('lO keys:', Object.keys(helpers).join(','));
console.log('MF type:', typeof helpers.MF, '| value:', String(helpers.MF).slice(0,80));
const mf = typeof helpers.MF === 'function' ? helpers.MF : (helpers.MF && helpers.MF.default);
if (typeof mf === 'function') {
  console.log('\nMF source (first 900 chars):');
  console.log(String(helpers.MF).slice(0, 900));
  try {
    const out = mf({ mobile: '13800000000', type: 7 }, ['mobile', 'type']);
    console.log('\nMF({mobile,type},[mobile,type]) =>');
    console.log(typeof out === 'object' ? JSON.stringify(out) : String(out));
  } catch (e) {
    console.log('\nMF threw:', e.message);
  }
} else {
  console.log('MF is', typeof helpers.MF);
}
"""


def main() -> int:
    JS.parent.mkdir(parents=True, exist_ok=True)
    JS.write_text(JS_CODE, encoding="utf-8")
    res = subprocess.run(["node", str(JS)], cwd=str(SIGNER),
                         capture_output=True, text=True, timeout=180)
    print(res.stdout[-3000:])
    if res.stderr.strip():
        print("stderr:", res.stderr[-1200:])
    return res.returncode


if __name__ == "__main__":
    raise SystemExit(main())
