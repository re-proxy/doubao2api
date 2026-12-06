"""Read sdk-glue.js — the web page's signature glue.

The login page loads:
    rc-client-security/web/glue/1.0.0.65-alpha.04/sdk-glue.js
    rc-client-security/c-webmssdk/1.0.0.43/webmssdk.es5.js

The first is the glue that installs window._SdkGlueInit (which the client's
passport code also checks for!) and configures the signature SDK. Reading it shows
exactly which requests get signed and how, which is what the passport calls need.

Downloads both and reports their surface.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import requests

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "signer" / "vendor"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/147.0.0.0 Safari/537.36")

URLS = {
    "sdk-glue.js":
        "https://lf-flow-web-cdn.doubao.com/obj/flow-doubao/rc-client-security/"
        "web/glue/1.0.0.65-alpha.04/sdk-glue.js",
    "webmssdk.es5.js":
        "https://lf-flow-web-cdn.doubao.com/obj/flow-doubao/rc-client-security/"
        "c-webmssdk/1.0.0.43/webmssdk.es5.js",
}


def main() -> int:
    s = requests.Session()
    s.headers.update({"User-Agent": UA})
    OUT.mkdir(parents=True, exist_ok=True)

    for name, url in URLS.items():
        try:
            r = s.get(url, timeout=40)
        except Exception as e:
            print("%-20s EXC %s" % (name, e))
            continue
        print("%-20s %s  %d bytes" % (name, r.status_code, len(r.content)))
        if r.status_code != 200:
            continue
        path = OUT / ("web-" + name)
        path.write_bytes(r.content)
        text = r.text

        print("  saved:", path.relative_to(ROOT))
        # what globals does it define?
        globals_found = set()
        for m in re.finditer(r"(?:window|self|globalThis)\.([A-Za-z_$][\w$]{2,30})\s*=", text):
            globals_found.add(m.group(1))
        print("  globals:", ", ".join(sorted(globals_found)[:14]) or "(none)")

        for key in ("_SdkGlueInit", "byted_acrawler", "frontierSign", "sign",
                    "enablePathList", "urlRewriteRules"):
            count = len(re.findall(re.escape(key), text))
            if count:
                print("  %-18s %d hits" % (key, count))

        # the init signature
        m = re.search(r"_SdkGlueInit", text)
        if m:
            seg = re.sub(r"\s+", " ", text[max(0, m.start() - 400): m.start() + 700])
            print("\n  --- _SdkGlueInit context ---")
            print("  " + seg[:900])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
