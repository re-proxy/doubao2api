"""doubao2api-client: the doubao2api surface, on the desktop-client protocol.

`doubao2api-client` reimplements the doubao2api surface on top of the *desktop
client* protocol: no browser, no Playwright, signing done by the client's own
bundled SDK.
"""

from __future__ import annotations

__version__ = "0.1.0"
__all__ = ["__version__", "DoubaoClient", "Session", "protocol", "params"]

from .client import DoubaoClient  # noqa: E402
from .session import Session  # noqa: E402
from . import params, protocol  # noqa: E402
