"""Live probe: is the *transport* (params + signature) accepted by doubao?

This deliberately runs without a login session, so a `not_logged_in` verdict is
the expected success mode once signing works. It prints the whole decision chain
so a regression in the fingerprint or the signing sidecar is obvious.

    python tools/verify_live.py [--unsigned] [--ttwid 1%7C...]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

try:  # upstream payloads are UTF-8; a GBK console would blow up mid-report
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

import requests  # noqa: E402

from doubao_client import params, protocol  # noqa: E402
from doubao_client.session import Session  # noqa: E402
from doubao_client.signer import Signer, SignerUnavailable  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--unsigned", action="store_true", help="skip signing (control run)")
    ap.add_argument("--ttwid", default="", help="ttwid cookie to seed the SDK with")
    ap.add_argument("--prompt", default="你好")
    args = ap.parse_args()

    sess = Session.load()
    http = requests.Session()
    http.headers.update(params.common_headers(sess))

    if not sess.cookies.get("ttwid") and not args.ttwid:
        # seed a real ttwid the way any browser would
        r = http.get(params.BASE_URL + "/chat/", timeout=20)
        print("seed GET /chat/ ->", r.status_code)
        sess.cookies.update({c.name: c.value for c in http.cookies})
    if args.ttwid:
        sess.cookies["ttwid"] = args.ttwid
    http.cookies.update(sess.cookies)

    body = protocol.chat_body(args.prompt, need_deep_think=0)
    raw = json.dumps(body, ensure_ascii=False)
    q = dict(params.common_params(sess))
    headers: dict[str, str] = {}

    if not args.unsigned:
        try:
            with Signer() as signer:
                sig = signer.sign(params.CHAT_PATH + "?aid=" + params.AID, body=raw,
                                  method="POST", ttwid=sess.cookies.get("ttwid", ""))
            for k, v in sig.headers.items():
                if k.lower() == "referer":
                    headers["Referer"] = v
                elif k.lower() in ("x-bogus", "x-ms-stub", "x-gnarly"):
                    headers[k] = v
                else:
                    q[k] = v
            print("signature   :", {k: (v[:24] + "…" if len(v) > 24 else v) for k, v in sig.headers.items()})
        except SignerUnavailable as e:
            print("SIGNER UNAVAILABLE:", e)
            return 2
    else:
        print("signature   : (none - control run)")

    url = params.BASE_URL + params.CHAT_PATH + "?" + "&".join("%s=%s" % (k, v) for k, v in q.items())
    print("POST", params.CHAT_PATH, "params:", len(q))
    resp = http.post(url, data=raw.encode(), headers=headers, timeout=60, stream=True)
    print("status      :", resp.status_code, resp.headers.get("content-type"))
    print("logid       :", resp.headers.get("x-tt-logid"))

    first = []
    for line in resp.iter_lines(decode_unicode=True):
        if line and line.startswith("data:"):
            first.append(line)
        if len(first) >= 3:
            break
    resp.close()
    frames = [json.loads(x[5:].strip()) for x in first if x[5:].strip() not in ("", "[DONE]")]
    print("first frames:", json.dumps(frames, ensure_ascii=False)[:600])

    codes = []
    for f in frames:
        try:
            payload = json.loads(f.get("event_data") or "{}")
        except Exception:
            payload = {}
        if isinstance(payload, dict) and payload.get("code"):
            codes.append(payload["code"])
    if not codes:
        print("verdict     : stream opened (signed request accepted)")
        return 0
    code = codes[0]
    if code in (710012000, 710012001):
        print("verdict     : NOT LOGGED IN (transport + signature accepted) -- good")
        return 0
    if code in (710022002, 710022004, 710022001):
        print("verdict     : RISK CONTROL / burst guard (see README 'limiting'; retry later)")
        return 1
    print("verdict     : upstream error code", code)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
