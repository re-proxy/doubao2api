"""One-shot pairing tokens for browser-driven login.

The architecture this supports:

    Docker (headless)                     user's machine
    ------------------                    ---------------
    /login/browser  ->  token  ------->   open the URL in a real browser
                        ^                 log in on doubao.com
                        |                 browser posts the cookies back
    /login/collect  <-  cookies  <------- (carrying the same token)

Why a token rather than "just post the cookies":

  * the collector must be callable from a browser on another machine, so it cannot
    rely on being loopback-only;
  * a token bounds the damage: single use, short TTL, and the token is the only
    thing an attacker would need to guess;
  * the payload is a live session, so accepting an anonymous POST would let anyone
    hand us a stranger's session — the token ties the payload to a login the server
    actually asked for.

Design: 32 random bytes, hex; consumed exactly once; TTL default 10 minutes.
"""

from __future__ import annotations

import secrets
import threading
import time
from dataclasses import dataclass, field
from typing import Any

DEFAULT_TTL = 600.0

# Any of these proves the browser actually logged in. The web build uses
# user_token/flow_cur_user_sec_id; sessionid belongs to the desktop client.
LOGIN_CREDENTIAL_KEYS = ("user_token", "flow_cur_user_sec_id",
                         "sessionid", "sessionid_ss", "sid_tt")


def has_login_credential(cookies: dict[str, str]) -> bool:
    return any(cookies.get(k) for k in LOGIN_CREDENTIAL_KEYS)


@dataclass
class Ticket:
    token: str
    created: float
    ttl: float
    note: str = ""
    state: str = "pending"            # pending | collected | expired
    cookies: dict[str, str] = field(default_factory=dict)
    device_id: str = ""
    collected_at: float = 0.0
    error: str = ""

    @property
    def expired(self) -> bool:
        return self.state != "collected" and (time.time() - self.created) > self.ttl

    def as_public(self) -> dict[str, Any]:
        """Never include the cookies themselves."""
        return {
            "token": self.token,
            "state": "expired" if self.expired else self.state,
            "created": int(self.created),
            "expires_in": max(0, int(self.ttl - (time.time() - self.created))),
            "note": self.note,
            "cookie_count": len(self.cookies),
            "device_id": self.device_id,
            "error": self.error,
        }


class TicketStore:
    """In-memory, thread-safe, bounded."""

    def __init__(self, ttl: float = DEFAULT_TTL, keep: int = 32) -> None:
        self.ttl = ttl
        self.keep = keep
        self._lock = threading.Lock()
        self._items: dict[str, Ticket] = {}

    def issue(self, note: str = "", ttl: float | None = None) -> Ticket:
        token = secrets.token_hex(32)
        ticket = Ticket(token=token, created=time.time(),
                        ttl=float(ttl if ttl is not None else self.ttl), note=note)
        with self._lock:
            self._items[token] = ticket
            self._trim()
        return ticket

    def get(self, token: str) -> Ticket | None:
        with self._lock:
            return self._items.get(token)

    def consume(self, token: str, cookies: dict[str, str],
                device_id: str = "") -> tuple[bool, str]:
        """Attach a result to a pending ticket. Returns (ok, reason)."""
        with self._lock:
            ticket = self._items.get(token)
            if ticket is None:
                return False, "unknown token"
            if ticket.state == "collected":
                return False, "token already used"
            if (time.time() - ticket.created) > ticket.ttl:
                ticket.state = "expired"
                return False, "token expired"
            if not cookies:
                return False, "no cookies supplied"
            if not has_login_credential(cookies):
                return False, ("the payload carries no login credential "
                               "(need user_token / flow_cur_user_sec_id / sessionid)")
            ticket.cookies = dict(cookies)
            ticket.device_id = device_id
            ticket.collected_at = time.time()
            ticket.state = "collected"
            return True, "ok"

    def _trim(self) -> None:
        if len(self._items) <= self.keep:
            return
        # drop the oldest, finished first
        ordered = sorted(self._items.values(), key=lambda t: t.created)
        for ticket in ordered:
            if len(self._items) <= self.keep:
                break
            if ticket.state != "pending" or ticket.expired:
                self._items.pop(ticket.token, None)


STORE = TicketStore()


def make_blob(token: str, cookies: dict[str, str], device_id: str = "") -> str:
    """Pack a session into a copy-paste-safe string for the offline path.

    Used when the browser that completed the login cannot reach this server at all
    (different physical machine, no tunnel). The blob is base64 JSON so it survives
    chat apps, shells and clipboard round-trips.
    """
    import base64
    import json

    payload = {"token": token, "device_id": device_id, "cookies": dict(cookies)}
    raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return base64.b64encode(raw).decode("ascii")


def read_blob(blob: str) -> tuple[dict[str, str], str, str]:
    """Return (cookies, device_id, token) from a blob. Raises ValueError."""
    import base64
    import json

    text = (blob or "").strip()
    # tolerate whitespace/newlines from copy-paste
    text = "".join(text.split())
    if not text:
        raise ValueError("空的内容")
    try:
        raw = base64.b64decode(text, validate=True)
    except Exception as e:
        raise ValueError("不是有效的 base64：%s" % e) from e
    try:
        payload = json.loads(raw.decode("utf-8"))
    except Exception as e:
        raise ValueError("内容不是预期的 JSON：%s" % e) from e
    cookies = payload.get("cookies") or {}
    if not isinstance(cookies, dict) or not cookies:
        raise ValueError("内容里没有 cookie")
    return ({str(k): str(v) for k, v in cookies.items()},
            str(payload.get("device_id") or ""),
            str(payload.get("token") or ""))
