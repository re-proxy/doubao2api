"""Persistent client identity + cookie jar.

The desktop client keeps a device identity locally (deviceregister) and a
cookie jar for the doubao.com origin. We reproduce both in a single JSON file
so a session can be handed around, and so `doubao-client login` can drop
cookies in without touching a browser.
"""

from __future__ import annotations

import json
import os
import random
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

DEFAULT_SESSION_PATH = Path(
    os.environ.get("DOUBAO_SESSION_FILE")
    or (Path(__file__).resolve().parent.parent / ".doubao_session.json")
)

# Cookies the API actually needs, in rough order of importance.
KEY_COOKIES = (
    "sessionid",
    "sessionid_ss",
    "sid_tt",
    "ttwid",
    "passport_csrf_token",
    "passport_csrf_token_default",
    "s_v_web_id",
    "msToken",
    "odin_tt",
    "uid_tt",
    "uid_tt_ss",
    "sid_guard",
    "passport_auth_status",
)


def _new_device_id() -> str:
    # 19-digit numeric device id, same shape the client registers.
    return str(random.randint(7_000_000_000_000_000_000, 7_999_999_999_999_999_999))


def restrict_to_current_user(path: Path) -> bool:
    """Best-effort: make the session file readable by this user only.

    The file holds live login cookies, so it should not be world-readable.
    On Windows `chmod` does nothing useful, so we try to drop inheritance and
    grant only the current account with `icacls`. A restricted (AppContainer /
    sandbox) token usually lacks WRITE_DAC and the call fails — we then report
    False instead of pretending it worked; `python -m doubao_client harden`
    re-runs it from a normal shell.
    """
    if os.name == "nt":
        user = os.environ.get("USERNAME") or ""
        if not user:
            return False
        try:
            res = subprocess.run(  # noqa: S603,S607
                ["icacls", str(path), "/inheritance:r", "/grant:r", "%s:F" % user],
                check=False, capture_output=True, timeout=15,
            )
            return res.returncode == 0
        except Exception:
            return False
    try:
        os.chmod(path, 0o600)
        return True
    except Exception:
        return False


@dataclass
class Session:
    cookies: dict[str, str] = field(default_factory=dict)
    device_id: str = ""
    tea_uuid: str = ""
    web_id: str = "0"
    created_at: float = 0.0
    note: str = ""

    def __post_init__(self) -> None:
        if not self.device_id:
            self.device_id = _new_device_id()
        if not self.tea_uuid:
            self.tea_uuid = self.device_id
        if not self.created_at:
            self.created_at = time.time()

    # -- cookie helpers ---------------------------------------------------- #
    def cookie_header(self) -> str:
        return "; ".join("%s=%s" % (k, v) for k, v in self.cookies.items() if v)

    def has_login(self) -> bool:
        """Is there a credential the WEB API recognises?

        Measured 2026-12-13 by capturing 501 real requests from a logged-in Chrome:

            the business requests carry  user_token, flow_cur_user_sec_id, ttwid,
            passport_csrf_token, s_v_web_id  -- and never sessionid.

        `sessionid` belongs to the desktop client's own system. A jar holding one (our
        old exports did) still gets 710012001 登录已过期 from /chat/completion, which is
        why "has sessionid" is not the same as "logged in".

        Both are accepted here so either kind of jar is importable, but the web key is
        what actually works.
        """
        return bool(
            self.cookies.get("user_token")
            or self.cookies.get("flow_cur_user_sec_id")
            or self.cookies.get("sessionid")
            or self.cookies.get("sessionid_ss")
            or self.cookies.get("sid_tt")
        )

    def has_web_login(self) -> bool:
        """The stricter test: a credential the web API is known to accept."""
        return bool(self.cookies.get("user_token")
                    or self.cookies.get("flow_cur_user_sec_id"))

    def missing_key_cookies(self) -> list[str]:
        return [k for k in KEY_COOKIES if not self.cookies.get(k)]

    # -- persistence -------------------------------------------------------- #
    def to_dict(self) -> dict[str, Any]:
        return {
            "cookies": self.cookies,
            "device_id": self.device_id,
            "tea_uuid": self.tea_uuid,
            "web_id": self.web_id,
            "created_at": self.created_at,
            "note": self.note,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Session":
        return cls(
            cookies=dict(data.get("cookies") or {}),
            device_id=str(data.get("device_id") or ""),
            tea_uuid=str(data.get("tea_uuid") or ""),
            web_id=str(data.get("web_id") or "0"),
            created_at=float(data.get("created_at") or 0.0),
            note=str(data.get("note") or ""),
        )

    def save(self, path: str | os.PathLike[str] | None = None) -> Path:
        target = Path(path) if path else DEFAULT_SESSION_PATH
        target.parent.mkdir(parents=True, exist_ok=True)
        blob = json.dumps(self.to_dict(), ensure_ascii=False, indent=2)
        # Atomic replace: write a sibling temp file, then swap it in. This also
        # keeps working after `doubao_client harden` has removed our write right
        # on the file itself — the directory still allows replacing the entry,
        # and replacing also keeps the hardened ACL from being silently reset.
        tmp = target.with_name(target.name + ".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(blob)
        try:
            os.replace(tmp, target)
        except OSError:
            tmp.unlink(missing_ok=True)
            raise
        gained = restrict_to_current_user(target)
        if not gained and os.name == "nt":
            # Reported once per process so it is visible but does not spam.
            import warnings

            warnings.warn(
                "could not tighten permissions on %s (no WRITE_DAC in this token); "
                "run `python -m doubao_client harden` from a normal terminal"
                % target.name, RuntimeWarning, stacklevel=2)
        return target

    @classmethod
    def load(cls, path: str | os.PathLike[str] | None = None) -> "Session":
        target = Path(path) if path else DEFAULT_SESSION_PATH
        if not target.exists():
            return cls()
        return cls.from_dict(json.loads(target.read_text(encoding="utf-8")))

    # -- import from other formats ------------------------------------------ #
    def import_cookie_string(self, raw: str) -> "Session":
        """Merge a `a=1; b=2` cookie header (from devtools / the client) into this session."""
        sess = self
        for part in raw.replace("\n", ";").split(";"):
            part = part.strip()
            if not part or "=" not in part:
                continue
            k, v = part.split("=", 1)
            sess.cookies[k.strip()] = v.strip()
        return sess
