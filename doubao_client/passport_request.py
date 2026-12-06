"""The passport request exactly as the client's own transport builds it.

Captured by running the real SDK (signer/transport_capture.js), which records the
config AFTER all three interceptors ran:

    POST /passport/web/send_code/
    Content-Type: application/x-www-form-urlencoded
    Accept: application/json, text/javascript
    x-tt-passport-csrf-token: <cookie>
    x-tt-passport-trace-id:  <8 hex>
    x-tt-passport-aid-sign:   <sha256 hex>
    body: mobile=13700000000&type=7            <- PLAINTEXT, not obfuscated

    params:
      ts=1796558400
      passport_jssdk_version=4.4.6             <- not 5.4.1
      passport_jssdk_type=normal               <- not lite
      is_from_ttaccountsdk=1
      aid=497858
      language=zh
      account_app_language=en-US
      sign=<sha256(sortedParams & app_key=...)>
      qs=<obfuscated index list>
      device_platform=web
      biz_trace_id=<8 hex>
      account_sdk_source_info=<obfuscated device dict>

Two corrections against my earlier code:
  * the body is plaintext; encryptParams is NOT applied to send_code here
  * `sign` and `qs` ARE required (appKey is set), computed over the sorted params

The `sign` algorithm, from the bundle's `vl()`:

    str = sorted(k=v for params except index 10) joined by &
    u   = `${str}&${extra}&app_key=${appKey}`
    sign = sha256(u)
    qs   = obfuscate(comma-joined remaining keys)

`obfuscate` is the same utf8 XOR 5 hex transform used elsewhere.
"""

from __future__ import annotations

import hashlib
import json
import re
import time
from pathlib import Path
from typing import Any

from . import passport_mix as pm

# From signer/captured_request.json (the client's own output).
SDK_VERSION = "4.4.6"
SDK_TYPE = "normal"
AID = 497858
APP_KEY = "2094abfccfaeaffd24c622475fba10"

LAST_CAPTURE = Path(__file__).resolve().parent.parent / "signer" / "captured_request.json"


def sorted_param_string(params: dict[str, Any]) -> str:
    """The `n(e, t)` helper: sorted `k=v`, objects JSON-encoded."""
    parts = []
    for key in sorted(params):
        value = params[key]
        if isinstance(value, (dict, list)):
            parts.append("%s=%s" % (key, json.dumps(value, separators=(",", ":"))))
        else:
            parts.append("%s=%s" % (key, value))
    return "&".join(parts)


def sign_body(body: str, params: dict[str, Any] | None = None,
              app_key: str = APP_KEY) -> tuple[str, str]:
    """Return (sign, qs), computed the way the transport does it.

    Verified against the capture:

        sign = sha256("&" + sorted(body) + "&app_key=" + APP_KEY)

    The leading "&" is the empty `q(params, 10)` string: the interceptor that signs
    runs BEFORE the one that adds ts/aid/jssdk_version, so at signing time the query
    is empty. `qs` is therefore "" unless more than 10 params already existed.
    """
    pairs = dict(p.split("=", 1) for p in body.split("&") if "=" in p)
    sorted_body = "&".join("%s=%s" % (k, pairs[k]) for k in sorted(pairs))
    head = sorted_body
    kept: list[str] = []
    if params:
        head, kept = sorted_param_string(params), sorted(params)
    signed = "%s&%s&app_key=%s" % ("", head, app_key)
    digest = hashlib.sha256(signed.encode("utf-8")).hexdigest()
    return digest, (pm.obfuscate(",".join(kept)) if kept else "")


def account_sdk_source_info(*, core: int = 16, width: int = 1024,
                            height: int = 768, plugins: int = 0) -> str:
    """The obfuscated browser fingerprint the transport attaches.

    Decoded from the client's own output (signer/captured_request.json):

        {"hardwareConcurrency":16, "webdriver":false, "chromedriver":false,
         "shelldriver":true, "plugins":0,
         "innerHeight":768, "innerWidth":1024, "outerHeight":768, "outerWidth":1024,
         "webgl":{}, "automation":{"s":"00000210","c":"0000","p":"0000000",
                                   "s1":"00000000","c1":"1000","p1":"0"},
         "performance":{}, "browser":{"t":"<ms timestamp>","bit_protocol":"",
                                     "bit_helper":false}}

    The field names are fixed by the SDK; inventing others makes the server reject the
    request with a bare 3052.
    """
    payload = {
        "hardwareConcurrency": core,
        "webdriver": False,
        "chromedriver": False,
        "shelldriver": True,
        "plugins": plugins,
        "innerHeight": height,
        "innerWidth": width,
        "outerHeight": height,
        "outerWidth": width,
        "webgl": {},
        "automation": {"s": "00000210", "c": "0000", "p": "0000000",
                       "s1": "00000000", "c1": "1000", "p1": "0"},
        "performance": {},
        "browser": {
            "t": str(int(time.time() * 1000)),
            "bit_protocol": "",
            "bit_helper": False,
        },
    }
    return pm.obfuscate(json.dumps(payload, separators=(",", ":"), ensure_ascii=False))


def biz_trace_id() -> str:
    return "%08x" % (int(time.time() * 1000) & 0xFFFFFFFF)


def ts() -> str:
    """The client pins ts to 12:00 UTC of the current day."""
    now = time.gmtime()
    return str(int(time.mktime((now.tm_year, now.tm_mon, now.tm_mday,
                                12, 0, 0, now.tm_wday, now.tm_yday, 0)))
               - time.timezone)


def build_send_code(mobile: str, code_type: int = 7, *,
                    csrf_token: str = "", device_id: str = "") -> dict[str, Any]:
    """Everything needed to POST /passport/web/send_code/ like the client."""
    trace = biz_trace_id()
    body = "mobile=%s&type=%s" % (mobile, code_type)
    # signed BEFORE the query params exist, which is why sign is over the body
    signature, qs = sign_body(body)

    params: dict[str, Any] = {
        "ts": ts(),
        "passport_jssdk_version": SDK_VERSION,
        "passport_jssdk_type": SDK_TYPE,
        "is_from_ttaccountsdk": 1,
        "aid": AID,
        "language": "zh",
        "account_app_language": "en-US",
        "device_platform": "web",
        "biz_trace_id": trace,
        "account_sdk_source_info": account_sdk_source_info(),
        "sign": signature,
        "qs": qs,
    }

    headers = {
        "Content-Type": "application/x-www-form-urlencoded",
        "Accept": "application/json, text/javascript",
        "x-tt-passport-trace-id": trace,
        "x-tt-passport-aid-sign": _aid_sign("/passport/web/send_code/"),
    }
    if csrf_token:
        headers["x-tt-passport-csrf-token"] = csrf_token

    return {
        "url": "/passport/web/send_code/",
        "headers": headers,
        "params": params,
        "body": body,
    }


def _aid_sign(path: str, aid: int = AID, app_key: str = APP_KEY,
              timestamp: str | None = None) -> str:
    """x-tt-passport-aid-sign, from the platform session key + path + ts."""
    from .passport_sign import hmac_chain

    stamp = timestamp or ts()
    key = hmac_chain(stamp, app_key, 32)
    import hmac as _hmac
    return _hmac.new(key, ("aid=%s&path=%s&ts=%s" % (aid, path.split("?")[0], stamp))
                     .encode("utf-8"), hashlib.sha256).hexdigest()
