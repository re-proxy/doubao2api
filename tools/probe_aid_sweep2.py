"""Where does the bundle use aid 497858, and which aids do the x8 routes want?

497858 appears in only two chunks (e07637, e09887), not in the passport module.
That is suspicious: the passport SDK gets its aid from configuration, so the value
is injected by whoever constructs it.

This shows the two uses and then sweeps the candidate aids against
/passport/send_activation_code/ with the obfuscated body and full jssdk params, so
whichever one the server accepts identifies the web application.
"""

from __future__ import annotations

import json
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(r"F:\Doubao_sandbox\recon\bizpak")


def show_uses() -> None:
    print("=== 497858 in the bundle ===")
    for name in ("e07637_8378.js", "e09887_10628.js"):
        f = ROOT / name
        if not f.exists():
            continue
        text = f.read_text(encoding="utf-8", errors="ignore")
        for m in list(re.finditer("497858", text))[:3]:
            seg = re.sub(r"\s+", " ", text[max(0, m.start() - 260): m.start() + 200])
            print("\n%s @%d\n  %s" % (name, m.start(), seg[:400]))


def sweep() -> int:
    import requests

    from doubao_client import passport_mix as pm
    from doubao_client.session import Session
    from probe_bisect import CURL, browser_parts

    BASE = "https://www.doubao.com"
    SEND = "/passport/send_activation_code/"
    # aids seen in the bundle plus the desktop one
    AIDS = ["497858", "1161", "2643", "2562", "176", "602"]
    MOBILE = "13800000000"

    bheaders, bcookies, burl = browser_parts(CURL)
    sess = Session.load()
    merged = dict(sess.cookies)
    merged.update(bcookies)
    base_q = dict(p.split("=", 1) for p in burl.split("?", 1)[1].split("&") if "=" in p) \
        if "?" in burl else {}
    base_q.pop("real_aid", None)

    body = json.dumps(pm.send_code_body(MOBILE), ensure_ascii=False).encode()
    headers = {
        "User-Agent": bheaders.get("User-Agent", ""),
        "Accept": "application/json",
        "Content-Type": "application/json",
        "Referer": BASE + "/chat/",
        "Origin": BASE,
    }

    print("\n\n=== aid sweep on %s ===" % SEND)
    for aid in AIDS:
        q = dict(base_q)
        q.update({
            "passport_jssdk_version": "5.4.1",
            "passport_jssdk_type": "lite",
            "is_from_ttaccountsdk": "1",
            "aid": aid,
            "language": "zh",
            "account_app_language": "zh-CN",
        })
        qs = "&".join("%s=%s" % kv for kv in q.items())
        h = dict(headers)
        # csrf per aid
        try:
            r = requests.get(BASE + "/passport/safe/csrf_token?" + qs,
                             headers=h, cookies=merged, timeout=25)
            token = (r.json().get("data") or {}).get("passport_csrf_token") or ""
        except Exception:
            token = ""
        if token:
            h["x-tt-passport-csrf-token"] = token
            merged["passport_csrf_token"] = token
        try:
            resp = requests.post(BASE + SEND + "?" + qs, headers=h, cookies=merged,
                                 data=body, timeout=35)
            d = resp.json()
            inner = d.get("data") or {}
            code = inner.get("error_code", "") or d.get("error_code", "")
            msg = inner.get("description", "") or d.get("message", "")
        except Exception as e:
            code, msg = "EXC", str(e)[:30]
        mark = " <== ACCEPTED" if str(code) in ("0", "1105") else ""
        print("  aid=%-8s code=%-7s %-26s%s" % (aid, code, str(msg)[:26], mark))
        if mark:
            return 0
        time.sleep(5)
    return 1


def main() -> int:
    show_uses()
    return sweep()


if __name__ == "__main__":
    raise SystemExit(main())
