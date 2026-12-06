"""The passport request signature (x-tt-passport-aid-sign).

`uz` installs a middleware that runs when BOTH appKey and aid are present:

    let u = Date.UTC(y, m, d, 12, 0, 0, 0)      // today 12:00 UTC
    let ts = String(u / 1000)
    let d  = hmacChain(ts, appKey, 32)          // see below
    let f  = `aid=${aid}&path=${path}&ts=${ts}`
    headers["x-tt-passport-aid-sign"] = hmac(d, f)
    params.ts = ts

and the bundle hard-codes the pair:

    new WebInterfaceSdk({ aid: 497858,
                          appKey: "2094abfccfaeaffd24c622475fba10".replace(...),
                          ... })

(the key is the literal in e07637_8378.js / e09887_10628.js)

`hmacChain(ts, appKey, 32)` is a PBKDF-like loop from the bundle:

    let out = new Uint8Array, i = ""
    while (out.length < r) {          // r = 32
        o++                            // counter starting at 1
        let seed = Uint8Array.from([...utf8(i), ...appKeyBytes, o])
        i = uY(utf8(ts), seed)         // uY = HMAC-SHA256
        out = Uint8Array.from([...out, ...utf8(i)])   // i is hex text -> its utf8
    }
    return out.slice(0, r)

and `uY(key, data)` is HMAC-SHA256(key, data).

This module reproduces it, so the signature can be computed without running the JS.
"""

from __future__ import annotations

import hashlib
import hmac
import time
from typing import Any

# From the bundle (e07637_8378.js @127019, e09887_10628.js @36274).
APP_KEY = "2094abfccfcefaeaffd24c622475fba10"
AID = 497858


def _hmac(key: bytes, data: bytes) -> bytes:
    return hmac.new(key, data, hashlib.sha256).digest()


def hmac_chain(ts: str, app_key: str, length: int = 32) -> bytes:
    """The bundle's key-stretching loop, byte for byte."""
    out = b""
    inner = ""
    counter = 0
    key_bytes = app_key.encode("utf-8")
    while len(out) < length:
        counter += 1
        seed = inner.encode("utf-8") + key_bytes + bytes([counter])
        inner = _hmac(ts.encode("utf-8"), seed).hex()
        out += inner.encode("utf-8")
    return out[:length]


def sign_path(path: str, *, aid: int | str = AID, app_key: str = APP_KEY,
              ts: str | None = None) -> dict[str, str]:
    """Return {"x-tt-passport-aid-sign": ..., "ts": ...} for a passport path."""
    if ts is None:
        # the client pins the timestamp to 12:00 UTC of the current day
        now = time.gmtime()
        noon = time.struct_time((now.tm_year, now.tm_mon, now.tm_mday,
                                 12, 0, 0, now.tm_wday, now.tm_yday, 0))
        ts = str(int(time.mktime(noon) - time.timezone))
    clean = str(path).split("?")[0]
    derived = hmac_chain(ts, app_key, 32)
    message = "aid=%s&path=%s&ts=%s" % (aid, clean, ts)
    return {
        "x-tt-passport-aid-sign": _hmac(derived, message.encode("utf-8")).hex(),
        "ts": ts,
    }
