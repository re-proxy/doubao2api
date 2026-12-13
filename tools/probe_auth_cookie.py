"""Which cookie actually authenticates Doubao's API? Not sessionid, apparently.

The request audit shows the fullest business request carries:

    ttwid, passport_csrf_token, passport_csrf_token_default, s_v_web_id,
    user_token, flow_cur_user_sec_id, feishu_dpop_keypair, LARK_SUITE_*

and NOT sessionid. Meanwhile our importer AND our session check both demand
sessionid. If user_token is what counts, then:
  * exporting "sessionid" is unnecessary for most calls
  * requiring it rejects perfectly good jars

Test the real endpoints with subsets of a captured jar to see which key matters.

    python tools/probe_auth_cookie.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

import requests  # noqa: E402

from doubao_client import im_protocol as im  # noqa: E402
from doubao_client.params import common_headers  # noqa: E402
from doubao_client.session import Session  # noqa: E402

BASE = "https://www.doubao.com"
AUDIT = Path(__file__).resolve().parent.parent / "reference" / "request_cookie_audit.json"


def probe(jar: dict[str, str], label: str) -> str:
    """POST one real chat turn and report whether upstream accepted the session."""
    body = im.chat_body("hi")
    headers = common_headers(Session())
    headers.update({"Content-Type": "application/json; encoding=utf-8",
                    "Referer": BASE + "/"})
    try:
        r = requests.post(BASE + "/chat/completion", json=body, headers=headers,
                          cookies=jar, stream=True, timeout=60)
    except Exception as e:
        return "EXC " + str(e)[:40]

    head = ""
    try:
        for i, frame in enumerate(im.iter_frames(r)):
            head += json.dumps(frame, ensure_ascii=False)
            if i >= 2:
                break
    except Exception:
        pass
    finally:
        r.close()

    if "710012001" in head or "登录已过期" in head:
        return "NOT LOGGED IN"
    if "710022" in head:
        return "RISK " + head[head.find("710022"):head.find("710022") + 9]
    if "text_block" in head:
        return "OK"
    return (head[:44] or "(empty)")


def main() -> int:
    live = Session.load()
    jar = dict(live.cookies)
    if not jar:
        print("没有本地 session 可用来取样")
        return 1

    audit = {}
    if AUDIT.exists():
        audit = json.loads(AUDIT.read_text(encoding="utf-8"))

    print("本地 jar 有 %d 个 cookie" % len(jar))
    browser_names = [c["name"] for c in (audit.get("browser_cookies") or [])]
    if browser_names:
        print("浏览器实测带的是 :", ", ".join(browser_names))
    print()

    # the order matters: narrow down from "everything" to "one key"
    trials: list[tuple[str, dict[str, str]]] = [
        ("全部 cookie", jar),
    ]
    # business set from the audit, intersected with what we actually have
    business = [n for n in ("ttwid", "user_token", "passport_csrf_token",
                            "passport_csrf_token_default", "s_v_web_id",
                            "flow_cur_user_sec_id") if n in jar]
    if business:
        trials.append(("业务集 (%d 个)" % len(business),
                       {k: jar[k] for k in business}))
    for single in ("user_token", "sessionid", "ttwid"):
        if single in jar:
            trials.append(("只有 " + single, {single: jar[single]}))
    if "sessionid" in jar:
        trials.append(("除 sessionid 外全部",
                       {k: v for k, v in jar.items() if k != "sessionid"}))

    print("%-28s %s" % ("case", "verdict"))
    for label, sub in trials:
        print("%-28s %s" % (label, probe(sub, label)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
