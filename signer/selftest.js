#!/usr/bin/env node
/**
 * selftest.js — prove the vendored SDK loads in jsdom and signs.
 *
 *   node selftest.js
 *
 * Loads `vendor/webmssdk.js` once, computes the client's `X-MS-STUB` with
 * ttwid `1%7Ctest`, prints the headers returned by `frontierSign`, and exits
 * non-zero if `X-Bogus` is missing or empty.
 */

'use strict';

const { loadSigner, buildStub, VENDOR_REL } = require('./server.js');

function main() {
  let signer;
  try {
    signer = loadSigner();
  } catch (e) {
    console.error('FAIL: could not load vendored SDK: ' + e.message);
    process.exit(1);
  }

  const ttwid = '1%7Ctest';
  const built = buildStub({ url: '/samantha/chat/completion?aid=497858&device_platform=web', ttwid });
  const started = Date.now();

  console.log('sdk            : ' + VENDOR_REL + ' (' + signer.vendorBytes + ' bytes)');
  console.log('sdk sha256     : ' + signer.vendorSha256);
  console.log('load (ms)      : ' + signer.loadMs);
  console.log('byted_acrawler : ' + signer.sdkKeys.join(', '));
  console.log('a_bogus api    : ' + (signer.capabilities.a_bogus ? 'present' : 'absent'));
  console.log('bdms global    : ' + (signer.capabilities.bdms ? 'present' : 'absent'));
  console.log('stub preimage  : ' + built.stubSource);
  console.log('stub (md5)     : ' + built.stub);

  let out;
  try {
    out = signer.sign({
      url: '/samantha/chat/completion?aid=497858&device_platform=web',
      body: '{"messages":[]}',
      method: 'POST',
      ttwid,
      referer: 'https://www.doubao.com/chat/',
    });
  } catch (e) {
    console.error('FAIL: sign threw: ' + e.message);
    process.exit(1);
  }

  console.log('sign (ms)      : ' + (Date.now() - started));
  console.log('headers        : ' + JSON.stringify(out.headers));
  console.log('meta           : ' + JSON.stringify(out.meta));

  const bogus = out.headers['X-Bogus'];
  if (typeof bogus !== 'string' || bogus.length === 0) {
    console.error('FAIL: X-Bogus missing or empty');
    process.exit(1);
  }

  // Sign a second time: the window must stay usable (the server reuses it).
  let again;
  try {
    again = signer.sign({ url: '/samantha/chat/completion?aid=497858', ttwid: '1%7Ctest2' });
  } catch (e) {
    console.error('FAIL: second sign threw: ' + e.message);
    process.exit(1);
  }
  if (!again.headers['X-Bogus']) {
    console.error('FAIL: second call returned no X-Bogus');
    process.exit(1);
  }
  if (again.headers['X-MS-STUB'] === built.stub) {
    console.error('FAIL: second call reused the first stub (ttwid not bound?)');
    process.exit(1);
  }
  console.log('second stub    : ' + again.headers['X-MS-STUB']);
  console.log('second X-Bogus : ' + again.headers['X-Bogus']);

  signer.close();
  console.log('OK: X-Bogus = ' + bogus);
  process.exit(0);
}

main();
