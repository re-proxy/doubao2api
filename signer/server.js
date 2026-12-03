#!/usr/bin/env node
/**
 * doubao-client-signer — local HTTP sidecar for the Doubao PC client's own
 * signature SDK.
 *
 * The client signs its HTTP requests with ByteDance's `webmssdk`
 * (`window.byted_acrawler`), which ships *inside* the unpacked client
 * (`app/local_webcontents/biz/biz.pak`). We do not reimplement it: we load the
 * vendored copy verbatim into jsdom once, and hand out signatures over a
 * loopback socket.
 *
 * Endpoints
 *   GET  /health -> {"ok":true,"sdk":"vendor/webmssdk.js","pid":N,"node":"vX.Y.Z",...}
 *   POST /sign   {"url":"/samantha/chat/completion?aid=497858","body":"...","method":"POST",
 *                 "ttwid":"1%7C...","referer":"https://www.doubao.com/","stub":"<optional md5>"}
 *                -> {"ok":true,"headers":{"X-Bogus":"...","X-MS-STUB":"...","referer":"..."}}
 *
 * Any failure answers HTTP 400 {"ok":false,"error":"..."} instead of crashing.
 * /sign calls are queued and served one at a time: the SDK keeps device state
 * on the window, so it is not obviously re-entrant.
 *
 * Usage: node server.js --port 0     (0 = pick a free port; prints "LISTENING <port>")
 */

'use strict';

const fs = require('fs');
const http = require('http');
const path = require('path');
const crypto = require('crypto');

const VENDOR_REL = 'vendor/webmssdk.js';
const VENDOR_PATH = path.join(__dirname, VENDOR_REL);
const ORIGIN = 'https://www.doubao.com';
const CHAT_URL = ORIGIN + '/chat/';
const DEFAULT_REFERER = 'https://www.doubao.com/';
const MAX_BODY = 1 << 20; // 1 MiB of JSON is plenty

/** Stub fields, in the exact order the client concatenates them. */
const STUB_FIELDS = ['device_platform', 'version_code', 'access_key', 'fpid', 'aid', 'ttwid'];
const STUB_DEFAULTS = {
  device_platform: 'web',
  version_code: '20800',
  access_key: '',
  fpid: '',
  aid: '497858',
  ttwid: '',
};

function md5Hex(s) {
  return crypto.createHash('md5').update(s, 'utf8').digest('hex');
}

/**
 * Rebuild the client's `X-MS-STUB`:
 *
 *   md5(`device_platform=..&version_code=..&access_key=..&fpid=..&aid=..&ttwid=..`)
 *
 * Values come from the defaults above, overridden by non-empty query params on
 * `url` (that is where the client keeps device_platform/aid), with the request's
 * `ttwid` taking precedence over the URL's.
 */
function buildStub({ url = '', ttwid = '' } = {}) {
  let search;
  try {
    search = new URL(String(url || '/'), ORIGIN).searchParams;
  } catch (e) {
    search = new URLSearchParams();
  }
  const values = Object.assign({}, STUB_DEFAULTS);
  for (const key of STUB_FIELDS) {
    const fromQuery = search.get(key);
    if (fromQuery !== null && fromQuery !== '') values[key] = fromQuery;
  }
  if (ttwid) values.ttwid = ttwid;
  const raw = `device_platform=${values.device_platform}&version_code=${values.version_code}` +
    `&access_key=${values.access_key}&fpid=${values.fpid}&aid=${values.aid}&ttwid=${values.ttwid}`;
  return { stub: md5Hex(raw), stubSource: raw, stubParams: values };
}

/** Load the vendored SDK into a jsdom window. Done once per process. */
function loadSigner({ vendorPath = VENDOR_PATH } = {}) {
  const t0 = Date.now();
  let source;
  try {
    source = fs.readFileSync(vendorPath, 'utf8');
  } catch (e) {
    throw new Error(
      'cannot read vendored SDK ' + vendorPath + ' (' + e.code + '); ' +
        'run: python tools/extract_assets.py'
    );
  }

  let JSDOM;
  try {
    ({ JSDOM } = require('jsdom'));
  } catch (e) {
    throw new Error(
      'jsdom is not installed in ' + __dirname + ' (run: npm install --cache ' +
      path.join(__dirname, '.npmcache') + '): ' + e.message
    );
  }

  const dom = new JSDOM('<!doctype html><html><head></head><body></body></html>', {
    url: CHAT_URL,
    referrer: DEFAULT_REFERER,
    runScripts: 'outside-only',
    pretendToBeVisual: true,
  });
  const window = dom.window;

  try {
    window.eval(source);
  } catch (e) {
    throw new Error('vendored SDK threw while evaluating: ' + (e && e.message));
  }

  const acrawler = window.byted_acrawler;
  if (!acrawler || typeof acrawler.frontierSign !== 'function') {
    throw new Error(
      'vendored SDK did not define window.byted_acrawler.frontierSign ' +
        '(got: ' + (acrawler ? Object.keys(acrawler).join(',') : 'undefined') + ')'
    );
  }

  const sdkKeys = Object.keys(acrawler).sort();
  const capabilities = {
    frontierSign: typeof acrawler.frontierSign === 'function',
    getReferer: typeof acrawler.getReferer === 'function',
    init: typeof acrawler.init === 'function',
    report: typeof acrawler.report === 'function',
    setConfig: typeof acrawler.setConfig === 'function',
    setTTWid: typeof acrawler.setTTWid === 'function',
    setTTWebid: typeof acrawler.setTTWebid === 'function',
    setTTWebidV2: typeof acrawler.setTTWebidV2 === 'function',
    setUserMode: typeof acrawler.setUserMode === 'function',
    // This build does not expose a_bogus (see PROVENANCE.md / report).
    a_bogus: sdkKeys.some((k) => /bogus/i.test(k)),
    bdms: !!window.bdms,
  };

  /** Bind the signature to the device cookie, as the real page does. */
  function bindDevice(ttwid) {
    const warnings = [];
    if (!ttwid) return warnings;
    try {
      window.document.cookie = 'ttwid=' + ttwid;
    } catch (e) {
      warnings.push('cookie: ' + e.message);
    }
    for (const fn of ['setTTWid', 'setTTWebid']) {
      if (typeof acrawler[fn] !== 'function') continue;
      try {
        acrawler[fn](ttwid);
      } catch (e) {
        warnings.push(fn + ': ' + e.message);
      }
    }
    return warnings;
  }

  /** Sign one request. Synchronous (the SDK is not async). */
  function sign({ url = '/', body = '', method = 'POST', ttwid = '', referer = '', stub = '' } = {}) {
    const warnings = [];
    const bound = bindDevice(ttwid);
    warnings.push(...bound);

    let stubValue;
    let source;
    if (stub) {
      stubValue = String(stub);
      source = 'caller';
    } else {
      const built = buildStub({ url, ttwid });
      stubValue = built.stub;
      source = built.stubSource;
    }

    let out;
    try {
      out = acrawler.frontierSign({ 'X-MS-STUB': stubValue });
    } catch (e) {
      throw new Error('frontierSign threw: ' + (e && e.message));
    }
    if (!out || typeof out !== 'object') {
      throw new Error('frontierSign returned ' + String(out));
    }
    const bogus = out['X-Bogus'];
    if (typeof bogus !== 'string' || bogus.length === 0) {
      throw new Error('frontierSign returned no X-Bogus (' + JSON.stringify(out).slice(0, 200) + ')');
    }

    const headers = {
      'X-Bogus': bogus,
      'X-MS-STUB': stubValue,
      referer: referer || DEFAULT_REFERER,
    };
    return {
      headers,
      meta: { stubSource: source, method: String(method || 'POST'), ttwidBound: !!ttwid, warnings },
    };
  }

  return {
    window,
    sign,
    sdkKeys,
    capabilities,
    vendorPath,
    vendorBytes: Buffer.byteLength(source, 'utf8'),
    vendorSha256: crypto.createHash('sha256').update(fs.readFileSync(vendorPath)).digest('hex'),
    loadMs: Date.now() - t0,
    close() {
      try {
        window.close();
      } catch (e) {
        /* ignore */
      }
    },
  };
}

// --------------------------------------------------------------------------- //
// HTTP layer
// --------------------------------------------------------------------------- //

function readJson(req) {
  return new Promise((resolve, reject) => {
    const chunks = [];
    let size = 0;
    req.on('data', (c) => {
      size += c.length;
      if (size > MAX_BODY) {
        reject(new Error('request body too large'));
        req.destroy();
        return;
      }
      chunks.push(c);
    });
    req.on('end', () => {
      const text = Buffer.concat(chunks).toString('utf8').trim();
      if (!text) return resolve({});
      try {
        const parsed = JSON.parse(text);
        if (parsed === null || typeof parsed !== 'object' || Array.isArray(parsed)) {
          return reject(new Error('JSON body must be an object'));
        }
        resolve(parsed);
      } catch (e) {
        reject(new Error('invalid JSON body: ' + e.message));
      }
    });
    req.on('error', reject);
  });
}

function send(res, status, obj) {
  const payload = Buffer.from(JSON.stringify(obj), 'utf8');
  res.writeHead(status, {
    'Content-Type': 'application/json; charset=utf-8',
    'Content-Length': payload.length,
    'Cache-Control': 'no-store',
  });
  res.end(payload);
}

function start({ port = 0, host = '127.0.0.1', quiet = false } = {}) {
  const sdk = loadSigner();
  const startedAt = Date.now();

  // The SDK mutates window state; serve /sign strictly one at a time.
  let queue = Promise.resolve();

  const server = http.createServer((req, res) => {
    const url = new URL(req.url || '/', 'http://' + host);
    const route = url.pathname.replace(/\/+$/, '') || '/';

    if (req.method === 'GET' && route === '/health') {
      return send(res, 200, {
        ok: true,
        sdk: VENDOR_REL,
        pid: process.pid,
        node: process.version,
        sdkSha256: sdk.vendorSha256,
        sdkBytes: sdk.vendorBytes,
        loadMs: sdk.loadMs,
        uptimeMs: Date.now() - startedAt,
        capabilities: sdk.capabilities,
        sdkKeys: sdk.sdkKeys,
      });
    }

    if (route === '/sign' && req.method === 'POST') {
      const run = queue
        .catch(() => {})
        .then(() =>
          readJson(req).then((payload) => {
            const out = sdk.sign(payload);
            send(res, 200, { ok: true, headers: out.headers, meta: out.meta });
          })
        )
        .catch((err) => {
          const message = (err && err.message) || String(err);
          if (!res.headersSent) send(res, 400, { ok: false, error: message });
          else res.end();
        });
      queue = run;
      return run;
    }

    if (req.method === 'GET' && route === '/') {
      return send(res, 200, { ok: true, endpoints: ['GET /health', 'POST /sign'] });
    }

    return send(res, 404, { ok: false, error: 'no route for ' + req.method + ' ' + route });
  });

  server.requestTimeout = 30000;
  server.headersTimeout = 15000;
  server.keepAliveTimeout = 5000;

  server.on('error', (err) => {
    process.stderr.write('signer: server error: ' + err.message + '\n');
    process.exitCode = 1;
  });

  return new Promise((resolve, reject) => {
    server.once('error', reject);
    server.listen(port, host, () => {
      server.removeListener('error', reject);
      const actual = server.address().port;
      // Machine-readable line: the Python side may probe /health instead.
      process.stdout.write('LISTENING ' + actual + '\n');
      if (!quiet) {
        process.stderr.write(
          'signer: listening on http://' + host + ':' + actual +
            ' (sdk=' + VENDOR_REL + ', ' + sdk.vendorBytes + 'B, loaded in ' + sdk.loadMs + 'ms)\n'
        );
      }
      resolve({ server, sdk, port: actual });
    });
  });
}

function parseArgs(argv) {
  const opts = { port: 0, host: '127.0.0.1', quiet: false };
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (a === '--port' || a === '-p') {
      const v = argv[++i];
      const n = Number(v);
      if (!Number.isInteger(n) || n < 0 || n > 65535) throw new Error('bad --port: ' + v);
      opts.port = n;
    } else if (a === '--host') {
      opts.host = argv[++i] || '127.0.0.1';
    } else if (a === '--quiet' || a === '-q') {
      opts.quiet = true;
    } else if (a === '--help' || a === '-h') {
      process.stdout.write('usage: node server.js [--port N] [--host 127.0.0.1] [--quiet]\n');
      process.exit(0);
    } else {
      process.stderr.write('signer: ignoring unknown argument ' + a + '\n');
    }
  }
  return opts;
}

async function main() {
  let opts;
  try {
    opts = parseArgs(process.argv.slice(2));
  } catch (e) {
    process.stderr.write('signer: ' + e.message + '\n');
    process.exit(2);
  }

  let started;
  try {
    started = await start(opts);
  } catch (e) {
    process.stderr.write('signer: failed to start: ' + ((e && e.message) || e) + '\n');
    process.exit(1);
  }

  const { server, sdk } = started;
  let shuttingDown = false;
  const shutdown = (sig) => {
    if (shuttingDown) return;
    shuttingDown = true;
    process.stderr.write('signer: ' + sig + ', shutting down\n');
    try {
      server.close();
    } catch (e) {
      /* ignore */
    }
    sdk.close();
    // Give in-flight sockets a moment, then leave.
    setTimeout(() => process.exit(0), 150).unref();
  };
  process.on('SIGINT', () => shutdown('SIGINT'));
  process.on('SIGTERM', () => shutdown('SIGTERM'));

  // A bug in the vendor SDK must not take the sidecar down; report per-request.
  process.on('uncaughtException', (e) => {
    process.stderr.write('signer: uncaught: ' + ((e && e.stack) || e) + '\n');
  });
  process.on('unhandledRejection', (e) => {
    process.stderr.write('signer: unhandled rejection: ' + ((e && e.stack) || e) + '\n');
  });
}

module.exports = { loadSigner, buildStub, start, md5Hex, VENDOR_PATH, VENDOR_REL, STUB_DEFAULTS, STUB_FIELDS, DEFAULT_REFERER };

if (require.main === module) {
  main();
}
