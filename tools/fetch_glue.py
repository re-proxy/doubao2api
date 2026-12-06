"""Use the web page's own security glue (_SdkGlueInit) instead of hand-signing.

Findings that change the approach:

  * doubao.com/login also uses aid 497858, so the aid was never the blocker.
  * The web page loads its own security stack, which the client's passport code is
    written to use:
        rc-client-security/web/glue/1.0.0.65-alpha.04/sdk-glue.js
        rc-client-security/c-webmssdk/1.0.0.43/webmssdk.es5.js
  * sdk-glue installs `window._SdkGlueInit`, which loads `bdms` (1.0.1.20) and
    `mssdk`, and the passport code we already drive checks for exactly that:
        if (t._SdkGlueInit) t._SdkGlueInit({bdms:{paths:n, boe}})
        else if (t.byted_acrawler) t.byted_acrawler.init({...enablePathList...})
    So a real `bdms` is what signs the passport requests — hand-rolling HMAC was a
    dead end for the paths bdms owns.

These two files are vendor code (ByteDance), so they are NOT committed; this tool
fetches them into signer/vendor/ for local experiments, the same way fetch_sdk.py
derives webmssdk.js from the client.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import requests

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "signer" / "vendor"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/147.0.0.0 Safari/537.36")

# Recovered from the login page's <script> tags.
GLUE = ("https://lf-flow-web-cdn.doubao.com/obj/flow-doubao/rc-client-security/"
        "web/glue/1.0.0.65-alpha.04/sdk-glue.js")
MSSDK = ("https://lf-flow-web-cdn.doubao.com/obj/flow-doubao/rc-client-security/"
         "c-webmssdk/1.0.0.43/webmssdk.es5.js")


def fetch(url: str, dest: Path) -> bool:
    if dest.exists() and dest.stat().st_size > 1000:
        print("%-28s already present (%d bytes)" % (dest.name, dest.stat().st_size))
        return True
    try:
        r = requests.get(url, timeout=60, headers={"User-Agent": UA})
    except Exception as e:
        print("%-28s FAILED: %s" % (dest.name, e))
        return False
    if r.status_code != 200:
        print("%-28s HTTP %s" % (dest.name, r.status_code))
        return False
    dest.write_bytes(r.content)
    print("%-28s fetched %d bytes" % (dest.name, len(r.content)))
    return True


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    ok = fetch(GLUE, OUT / "web-sdk-glue.js")
    ok = fetch(MSSDK, OUT / "web-webmssdk.es5.js") and ok
    if not ok:
        return 1
    print("\nvendor files (not committed):")
    for name in ("web-sdk-glue.js", "web-webmssdk.es5.js"):
        p = OUT / name
        if p.exists():
            print("  %-28s %d bytes" % (name, p.stat().st_size))
    print("\nnext: signer/passport_bdms.js launches the glue in jsdom and lets it"
          " sign the passport paths")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
