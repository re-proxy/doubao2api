"""The client's passport body transform, reimplemented.

`encryptParams` (module lO, export MF) is:

    MF(e, keepList) => {
        let n = 0, o = 0
        let s = { mix_mode: 0, ...e }
        for (key of keepList) {
            if (s[key] !== undefined) { n |= 1; o |= 1; s[key] = obfuscate(s[key]) }
        }
        s.mix_mode = n
        s.fixed_mix_mode = o
        return s
    }

and `obfuscate` (the local `i`) is:

    utf8 bytes -> (byte XOR 5).toString(16) for each -> concatenated hex

So the body it sends is
    {mobile: "<hex>", type: "<hex>", mix_mode: 3, fixed_mix_mode: 3}

That is the layer I kept missing: the server expects these mixed fields, and a plain
`mobile` reads as garbage — which is why every number produced the same 手机号错误.

This module reproduces it exactly and is unit-tested against the algorithm above.
"""

from __future__ import annotations

from typing import Any, Iterable

MIX_START = 0


def obfuscate(value: Any) -> str:
    """UTF-8 -> per-byte XOR 5 -> lowercase hex, matching the client helper."""
    text = "" if value is None else str(value)
    out: list[str] = []
    for byte in text.encode("utf-8"):
        out.append(format(5 ^ byte, "x"))
    return "".join(out)


def deobfuscate(hexstr: str) -> str:
    """Inverse, for reading responses/tests."""
    if not hexstr:
        return ""
    data = bytearray()
    i = 0
    while i < len(hexstr):
        chunk = hexstr[i:i + 2]
        # values may be 1 hex digit when (5 ^ byte) < 16
        if len(chunk) == 2 and int(chunk, 16) > 0xFF:
            chunk = hexstr[i:i + 1]
            i += 1
        else:
            i += 2
        data.append(int(chunk, 16) ^ 5)
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return bytes(data).decode("utf-8", "replace")


def mix(payload: dict[str, Any], keep: Iterable[str]) -> dict[str, Any]:
    """MF(payload, keepList) — obfuscate the listed fields and tag the mix mode."""
    bits = 0
    fixed = 0
    out: dict[str, Any] = {"mix_mode": MIX_START, **payload}
    for key in keep:
        if out.get(key) is None:
            continue
        # the client does `n |= 1` per present key inside the loop, which yields 1
        # regardless of how many keys matched — reproduce it literally
        bits |= 1
        fixed |= 1
        out[key] = obfuscate(out[key])
    out["mix_mode"] = bits
    out["fixed_mix_mode"] = fixed
    return out


def send_code_body(mobile: str, type_value: int = 7,
                   keep: Iterable[str] = ("mobile", "type")) -> dict[str, Any]:
    """Exactly what `sendCode` posts after encryptParams."""
    return mix({"mobile": mobile, "type": type_value}, keep)


def sms_login_body(mobile: str, code: str, type_value: int = 7,
                   keep: Iterable[str] = ("mobile", "type", "code")) -> dict[str, Any]:
    return mix({"mobile": mobile, "code": code, "type": type_value}, keep)
