"""The desktop client obtains a CLIENT CERTIFICATE before it can call passport.

Doubao.dll contains:
    /passport/ticket_guard/get_client_cert/
    /passport/ticket_guard/...
plus earlier finds:
    getGeneralSDKParams() -> {did, device_id, iid}
    desc_url: https://zjsms.com/...   (help link shown on rejection)

That points at a mutual-auth layer: the client proves its identity with a certificate
issued by the platform, and only then are passport routes open. Our requests carry no
such certificate — which fits the observed asymmetry:

    send_code                 -> 3052 (empty description: rejected before parsing)
    check_mobile_registered   -> 16   (explicitly "application not permitted")
    send_activation_code      -> 16
    /passport/mobile/send_code-> 16

This tool finds everything the bundle says about ticket_guard so the protocol can be
understood, and reports whether the cert endpoint is reachable without it.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

import requests  # noqa: E402

from doubao_client.session import Session  # noqa: E402
from probe_bisect import CURL, browser_parts  # noqa: E402

ROOT = Path(r"F:\Doubao_sandbox\recon\bizpak")
BASE = "https://www.doubao.com"


def scan_bundle() -> None:
    print("=== ticket_guard / client cert mentions in the bundle ===")
    hits = 0
    for f in sorted(ROOT.glob("*.js")):
        try:
            text = f.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        for kw in ("ticket_guard", "get_client_cert", "client_cert"):
            for m in list(re.finditer(kw, text))[:1]:
                seg = re.sub(r"\s+", " ", text[max(0, m.start() - 300):m.start() + 400])
                print("\n%s | %s @%d\n  %s" % (f.name, kw, m.start(), seg[:600]))
                hits += 1
                if hits >= 6:
                    return
    if not hits:
        print("  (not present in biz.pak — it lives in Doubao.dll's native code)")


def probe_cert_endpoint() -> None:
    print("\n\n=== is the cert endpoint reachable? ===")
    bheaders, bcookies, burl = browser_parts(CURL)
    jar = dict(Session.load().cookies)
    jar.update(bcookies)
    q = dict(p.split("=", 1) for p in burl.split("?", 1)[1].split("&") if "=" in p) \
        if "?" in burl else {}
    q.pop("real_aid", None)
    q.update({"aid": "497858", "device_platform": "web", "language": "zh"})
    qs = "&".join("%s=%s" % kv for kv in q.items())

    for path, method in (
        ("/passport/ticket_guard/get_client_cert/", "POST"),
        ("/passport/ticket_guard/", "GET"),
    ):
        try:
            if method == "GET":
                r = requests.get(BASE + path + "?" + qs, cookies=jar, timeout=25,
                                 headers={"User-Agent": bheaders.get("User-Agent", "")})
            else:
                r = requests.post(BASE + path + "?" + qs, cookies=jar, timeout=25,
                                  data=b"{}",
                                  headers={"User-Agent": bheaders.get("User-Agent", ""),
                                           "Content-Type": "application/json"})
            try:
                d = r.json()
                inner = d.get("data") or {}
                print("  %-44s %s code=%s %s"
                      % (path, r.status_code,
                         inner.get("error_code", d.get("error_code")),
                         str(inner.get("description") or d.get("message") or "")[:30]))
            except Exception:
                print("  %-44s %s %s" % (path, r.status_code, r.text[:60].replace("\n", " ")))
        except Exception as e:
            print("  %-44s EXC %s" % (path, str(e)[:40]))


def main() -> int:
    scan_bundle()
    probe_cert_endpoint()
    print("\n\n=== interpretation ===")
    print("  A certificate-gated password/passport flow would explain every rejection:")
    print("    3052 = rejected before the body is parsed")
    print("    16   = this application is not on the route's allowlist")
    print("  and it is exactly what a desktop client can do and a bare HTTP client cannot.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
