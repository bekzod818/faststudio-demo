"""Security headers for the host's own responses (FastStudio sets the admin's)."""

from __future__ import annotations

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

HOST_HEADERS = {
    "x-content-type-options": "nosniff",
    "x-frame-options": "DENY",
    "referrer-policy": "same-origin",
    "cross-origin-resource-policy": "same-origin",
}
#: The host serves no pages of its own: only the redirect to the admin and /healthz.
HOST_CSP = "default-src 'none'; frame-ancestors 'none'"


class HostSecurityHeaders:
    def __init__(self, app: ASGIApp, admin_prefix: str = "/admin") -> None:
        self.app = app
        self.admin_prefix = admin_prefix

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        path = scope.get("path", "") if scope["type"] == "http" else ""
        if (
            scope["type"] != "http"
            or path == self.admin_prefix
            or path.startswith(self.admin_prefix + "/")
        ):
            await self.app(scope, receive, send)
            return

        async def with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                for name, value in HOST_HEADERS.items():
                    headers.setdefault(name, value)
                headers.setdefault("content-security-policy", HOST_CSP)
            await send(message)

        await self.app(scope, receive, with_headers)
