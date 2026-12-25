"""A per-client limit on admin writes (FastStudio 1.0 limits only sign-in).

Pure ASGI middleware on the host app: every POST, PUT, PATCH or DELETE under
the admin API counts against the client's IP address in a sliding window.
Over the limit the request is answered ``429`` in FastStudio's error shape,
with ``Retry-After``, before it reaches the admin. The client address is the
one uvicorn sets; behind Caddy run uvicorn with ``--proxy-headers`` and
``--forwarded-allow-ips`` set to the proxy (see docs/deploy.md).
"""

from __future__ import annotations

import json
import math
import time
from collections import OrderedDict, deque
from collections.abc import Callable

from starlette.types import ASGIApp, Receive, Scope, Send

UNSAFE = frozenset({"POST", "PUT", "PATCH", "DELETE"})


class WriteRateLimit:
    def __init__(
        self,
        app: ASGIApp,
        *,
        limit: int,
        window_seconds: int,
        prefix: str = "/admin/api/",
        max_clients: int = 10_000,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.app = app
        self.limit = limit
        self.window = window_seconds
        self.prefix = prefix
        self.max_clients = max_clients
        self.clock = clock
        self._hits: OrderedDict[str, deque[float]] = OrderedDict()

    def _retry_after(self, client: str) -> int | None:
        """Record one write; return seconds to wait if it is over the limit."""
        now = self.clock()
        hits = self._hits.pop(client, None) or deque()
        while hits and hits[0] <= now - self.window:
            hits.popleft()
        self._hits[client] = hits  # most recently used last
        while len(self._hits) > self.max_clients:
            self._hits.popitem(last=False)
        if len(hits) >= self.limit:
            return max(1, math.ceil(hits[0] + self.window - now))
        hits.append(now)
        return None

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if (
            scope["type"] == "http"
            and scope["method"] in UNSAFE
            and scope["path"].startswith(self.prefix)
        ):
            client = scope.get("client")
            wait = self._retry_after(client[0] if client else "unknown")
            if wait is not None:
                await _too_many(send, wait)
                return
        await self.app(scope, receive, send)


async def _too_many(send: Send, wait: int) -> None:
    body = json.dumps(
        {
            "error": {
                "code": "rate_limited",
                "message": "Too many changes from this address. Try again later.",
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
