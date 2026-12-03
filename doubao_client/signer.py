"""Signing bridge.

The client signs its HTTP requests with ByteDance's `webmssdk`
(`window.byted_acrawler`), which ships *inside* the unpacked client
(``app/local_webcontents/biz/biz.pak``). We do not reimplement that VM: we run
the vendor SDK unmodified inside jsdom in a small Node sidecar and ask it for
signatures over a local socket.

Contract (also implemented by ``signer/server.js``):

    GET  /health
        -> {"ok": true, "sdk": "<file>", "pid": 1234}
    POST /sign
        {"url": "/samantha/chat/completion?aid=...", "body": "<json>", "method": "POST", "ttwid": "..."}
        -> {"ok": true, "headers": {"X-Bogus": "...", "X-MS-STUB": "...", "referer": "..."}}
"""

from __future__ import annotations

import json
import os
import socket
import subprocess
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
SIGNER_DIR = Path(os.environ.get("DOUBAO_SIGNER_DIR") or (ROOT / "signer"))
SIDECAR = SIGNER_DIR / "server.js"


class SignerUnavailable(RuntimeError):
    pass


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@dataclass
class Signature:
    headers: dict[str, str]

    def as_query(self) -> dict[str, str]:
        """Values that belong in the query string rather than headers."""
        return {k: v for k, v in self.headers.items() if k in ("a_bogus", "X-Bogus", "msToken")}


class Signer:
    """Manage the Node signing sidecar."""

    def __init__(self, port: int | None = None, node: str = "node", autostart: bool = True) -> None:
        self.port = port or int(os.environ.get("DOUBAO_SIGNER_PORT") or 0)
        self.node = node
        self.autostart = autostart
        self._proc: subprocess.Popen[bytes] | None = None
        self._owned = False

    # -- lifecycle ---------------------------------------------------------- #
    @property
    def base(self) -> str:
        return "http://127.0.0.1:%d" % self.port

    def start(self, timeout: float = 30.0) -> None:
        if self.port and self._health(timeout=0.6):
            return  # someone already runs it
        if not self.autostart:
            raise SignerUnavailable("signer sidecar not running and autostart is disabled")
        if not SIDECAR.exists():
            raise SignerUnavailable(
                "signer sidecar missing: %s (run: python tools/extract_assets.py)" % SIDECAR
            )
        if not self.port:
            self.port = _free_port()
        cmd = [self.node, str(SIDECAR), "--port", str(self.port)]
        self._proc = subprocess.Popen(  # noqa: S603
            cmd,
            cwd=str(SIGNER_DIR),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            stdin=subprocess.DEVNULL,
        )
        self._owned = True
        deadline = time.time() + timeout
        while time.time() < deadline:
            if self._health(timeout=0.5):
                return
            if self._proc.poll() is not None:
                raise SignerUnavailable(
                    "signer sidecar exited with code %s; run `node %s` to see why"
                    % (self._proc.returncode, SIDECAR)
                )
            time.sleep(0.15)
        raise SignerUnavailable("signer sidecar did not become healthy in %.0fs" % timeout)

    def stop(self) -> None:
        if self._proc and self._owned and self._proc.poll() is None:
            self._proc.terminate()
            try:
                self._proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self._proc.kill()
        self._proc = None

    def __enter__(self) -> "Signer":
        self.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self.stop()

    # -- protocol ----------------------------------------------------------- #
    def _health(self, timeout: float = 2.0) -> bool:
        if not self.port:
            return False
        try:
            with urllib.request.urlopen(self.base + "/health", timeout=timeout) as r:
                return json.loads(r.read().decode()) .get("ok") is True
        except Exception:
            return False

    def sign(self, url: str, body: str = "", method: str = "POST",
             ttwid: str = "", referer: str = "") -> Signature:
        if not self.port:
            self.start()
        payload = json.dumps({
            "url": url, "body": body, "method": method, "ttwid": ttwid, "referer": referer,
        }).encode()
        req = urllib.request.Request(self.base + "/sign", data=payload,
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=15) as r:
                data: dict[str, Any] = json.loads(r.read().decode())
        except urllib.error.HTTPError as e:  # pragma: no cover - surfaced to caller
            raise SignerUnavailable("sign endpoint returned %s: %s" % (e.code, e.read()[:300]))
        except Exception as e:
            raise SignerUnavailable("sign request failed: %s" % e)
        if not data.get("ok"):
            raise SignerUnavailable("sign failed: %s" % data.get("error"))
        return Signature(headers={str(k): str(v) for k, v in (data.get("headers") or {}).items()})
