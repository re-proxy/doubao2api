"""Request fingerprint for the desktop client.

Every value here was read out of the unpacked client (2.37.18); the comment on
each block names the file/offset it came from so it can be re-verified:

* ``app/manifest.json``                     -> version / channel / chromium
* ``local_webcontents/biz/env.json``         -> runtime version source (1.0.10.4464)
* ``biz.pak`` entry e07207 (chunk_@flow-web) -> /samantha/chat/completion params
* ``biz.pak`` entry e08577 (getCommonParams) -> desktop-only extras
"""

from __future__ import annotations

import os
from typing import Any

BASE_URL = "https://www.doubao.com"

# The main chat endpoint (docs/CLIENT_PROTOCOL.md §0). The older
# `/samantha/chat/completion` is a side endpoint: no multi-turn, no reasoning.
CHAT_PATH = "/chat/completion"
LEGACY_CHAT_PATH = "/samantha/chat/completion"

# Identity bootstrap: only a ttwid issued by doubao itself is accepted; the
# union register endpoint is a fallback for degraded networks.
BOOTSTRAP_PAGE = BASE_URL + "/chat/"
TTWID_REGISTER = "https://ttwid.bytedance.com/ttwid/union/register/"
CHAT_ASYNC_PATH = "/samantha/chat/async/stream"
CONVERSATION_HISTORY_PATH = "/samantha/chat/thread/history"
FEEDBACK_PATH = "/samantha/chat/message/feedback"

AID = "497858"
PC_VERSION = "2.37.18"
CHROMIUM_VERSION = "147.0.7727.149"
CHANNEL = os.environ.get("DOUBAO_CHANNEL", "1001")
VERSION_CODE = "20800"

# The client derives runtime_version from biz/env.json ("1.0.10.4464") with:
#   `${Number(p[2])+1}.${Number(q[0:2])}.${Number(q[2:4])}` over q = p[3].zfill(4)
BIZ_RUNTIME_VERSION = "1.0.10.4464"


def runtime_version(source: str = BIZ_RUNTIME_VERSION) -> str:
    parts = source.split(".")
    if len(parts) < 4:
        return source
    major, minor = parts[2], parts[3]
    q = minor.zfill(4)
    return "%d.%d.%d" % (int(major) + 1, int(q[:2]), int(q[2:]))


RUNTIME_VERSION = runtime_version()

USER_AGENT = os.environ.get("DOUBAO_USER_AGENT") or (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Doubao/%s Chrome/%s Electron/%s Safari/537.36"
    % (PC_VERSION, CHROMIUM_VERSION, CHROMIUM_VERSION)
)


def common_params(session: Any) -> dict[str, str]:
    """Query parameters every request carries.

    `DOUBAO_AID_MODE` selects the set (default "desktop", the measured client set):

        desktop   the full desktop parameter block, including aid/real_aid
        minimal   only device_id / tea_uuid / device_platform / language / region

    Note on a past misdiagnosis: 710022004 and 710022002 were read as "risk control
    that waiting cannot clear". They were in fact surface symptoms of an expired
    session; the raw body says 710012001 "登录已过期". Do not change this on the
    strength of those codes — check the raw response first.
    """
    mode = os.environ.get("DOUBAO_AID_MODE", "desktop").strip().lower()
    if mode == "minimal":
        p: dict[str, str] = {
            "device_platform": "web",
            "language": "zh",
            "region": "cn",
        }
        if session.device_id:
            p["device_id"] = session.device_id
        if session.tea_uuid:
            p["tea_uuid"] = session.tea_uuid
        return p

    return {
        "aid": AID,
        "real_aid": AID,
        "device_platform": "web",
        "pkg_type": "release_version",
        "version_code": VERSION_CODE,
        "language": "zh",
        "browser_language": "zh-CN",
        "region": "cn",
        "sys_region": "cn",
        "samantha_web": "1",
        "use-olympus-account": "1",
        "web_id": "0",
        "is_new_user": "0",
        "device_id": session.device_id,
        "tea_uuid": session.tea_uuid,
        "pc_version": PC_VERSION,
        "runtime_version": RUNTIME_VERSION,
        "runtime": "local_web",
        # desktop-only extras (client getCommonParams)
        "doubao_device_platform": "pc",
        "doubao_pc_version": PC_VERSION,
        "client_platform": "pc_client",
        "chromium_version": CHROMIUM_VERSION,
        "channel": CHANNEL,
        "fp": "verify_%s" % session.device_id,
    }


def common_headers(session: Any) -> dict[str, str]:
    return {
        "Content-Type": "application/json",
        "Agw-Js-Conv": "str",
        "Accept": "text/event-stream",
        "Accept-Language": "zh-CN,zh;q=0.9",
        "Origin": BASE_URL,
        "Referer": BASE_URL + "/chat/",
        "User-Agent": USER_AGENT,
    }
