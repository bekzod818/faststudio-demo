"""Per-client limits on admin writes and exports (FastStudio 1.0 limits only sign-in).

Pure ASGI middleware on the host app. Every POST, PUT, PATCH or DELETE under
the admin API counts against the client's write budget, and every export
(``GET .../models/<model>/export``, which builds up to 25,000 rows in the
process) against a separate, smaller export budget, both in a sliding window.
Over a limit the request is answered ``429`` in FastStudio's error shape,
with ``Retry-After``, before it reaches the admin.

The client is the address uvicorn sets (behind Caddy: ``--proxy-headers`` with
``FORWARDED_ALLOW_IPS`` set to Caddy's subnet, see docs/deploy.md). IPv6
clients are counted per /64, since one host usually controls a whole /64.
"""

from __future__ import annotations

import ipaddress
import json
import math
import re
import time
from collections import OrderedDict, deque
from collections.abc import Callable

from starlette.types import ASGIApp, Receive, Scope, Send

UNSAFE = frozenset({"POST", "PUT", "PATCH", "DELETE"})
_EXPORT = re.compile(r"models/[^/]+/export/?$")


def client_key(host: str) -> str:
    """The budget a client address counts against: IPv4 as is, IPv6 per /64."""
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return host
    if isinstance(address, ipaddress.IPv6Address):
        if address.ipv4_mapped is not None:
            return str(address.ipv4_mapped)
        return str(ipaddress.IPv6Network((address, 64), strict=False))
    return str(address)


class WriteRateLimit:
    def __init__(
        self,
        app: ASGIApp,
        *,
        limit: int,
        window_seconds: int,
        export_limit: int | None = None,
        prefix: str = "/admin/api/",
        max_clients: int = 10_000,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.app = app
        self.limit = limit
        self.export_limit = limit if export_limit is None else export_limit
        self.window = window_seconds
        self.prefix = prefix
        self.max_clients = max_clients
        self.clock = clock
        self._hits: OrderedDict[str, deque[float]] = OrderedDict()

    def _retry_after(self, client: str, limit: int | None = None) -> int | None:
        """Record one request; return seconds to wait if it is over the limit."""
        limit = self.limit if limit is None else limit
        now = self.clock()
        hits = self._hits.pop(client, None) or deque()
        while hits and hits[0] <= now - self.window:
            hits.popleft()
        self._hits[client] = hits  # most recently used last
        while len(self._hits) > self.max_clients:
            self._hits.popitem(last=False)
        if len(hits) >= limit:
            return max(1, math.ceil(hits[0] + self.window - now))
        hits.append(now)
        return None

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope["path"].startswith(self.prefix):
            client = scope.get("client")
            key = client_key(client[0]) if client else "unknown"
            wait = None
            if scope["method"] in UNSAFE:
                wait = self._retry_after(f"write {key}")
            elif scope["method"] == "GET" and _EXPORT.search(scope["path"]):
                wait = self._retry_after(f"export {key}", self.export_limit)
            if wait is not None:
                await _too_many(send, wait)
                return
        await self.app(scope, receive, send)


async def _too_many(send: Send, wait: int) -> None:
    body = json.dumps(
        {
            "error": {
                "code": "rate_limited",
                "message": "Too many requests from this address. Try again later.",
                "details": None,
            }
        }
    ).encode()
    await send(
        {
            "type": "http.response.start",
            "status": 429,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(body)).encode()),
                (b"retry-after", str(wait).encode()),
                (b"cache-control", b"no-store"),
            ],
        }
    )
    await send({"type": "http.response.body", "body": body})
