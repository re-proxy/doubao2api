// Locate the client's passport SDK inside the packed bundle and see whether it
// can be instantiated under jsdom.
//
// Goal: stop guessing at the wire body. `sendCode(mobile)` routes the payload
// through `encryptParams`, which the SDK injects — so a plaintext replay cannot
// work. If we can load that module here, the SDK builds the request for us.
//
// This is a *search* step: the bundle is a webpack chunk with numeric module ids,
// so first find which chunk defines the passport surface (SEND_MOBILE_CODE +
// WebInterfaceSdk) and how it is exported.

const fs = require('fs');
const path = require('path');

const BIZPAK = process.env.DOUBAO_BIZPAK || 'F:/Doubao_sandbox/recon/bizpak';

function scan() {
  const files = fs.readdirSync(BIZPAK).filter((f) => f.endsWith('.js'));
  const hits = [];
  for (const f of files) {
    const full = path.join(BIZPAK, f);
    let text;
    try {
      const st = fs.statSync(full);
      if (st.size > 8 * 1024 * 1024) continue;      // skip giant vendor blobs
      text = fs.readFileSync(full, 'utf8');
    } catch {
      continue;
    }
    if (!text.includes('SEND_MOBILE_CODE')) continue;
    const hasSdk = text.includes('WebInterfaceSdk');
    const hasEncrypt = text.includes('encryptParams');
    hits.push({
      file: f,
      bytes: text.length,
      sdk: hasSdk,
      encrypt: hasEncrypt,
      modules: (text.match(/\d{3,6}\(e,t,r\)\{/g) || []).length,
    });
  }
  hits.sort((a, b) => (b.sdk + b.encrypt) - (a.sdk + a.encrypt) || a.bytes - b.bytes);
  return hits;
}

function main() {
  const hits = scan();
  console.log(`chunks mentioning SEND_MOBILE_CODE: ${hits.length}`);
  for (const h of hits.slice(0, 12)) {
    console.log(
      `  ${h.file}  ${String(h.bytes).padStart(8)}B  sdk=${h.sdk} encrypt=${h.encrypt} modules~${h.modules}`
    );
  }
  const best = hits.find((h) => h.sdk && h.encrypt) || hits[0];
  if (best) {
    console.log(`\nbest candidate: ${best.file}`);
    console.log('  (next step: extract its module map and instantiate WebInterfaceSdk)');
  } else {
    console.log('\nno candidate found');
  }
}

main();
