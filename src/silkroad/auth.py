"""The demo's auth backend: contrib.auth with every account-changing endpoint off.

Demo accounts are shared by every visitor, so nobody may change a password
(own or other's) or end other visitors' sessions with "sign out everywhere".
FastStudio 1.0 switches these off per backend, not per account, so the
wrapper removes the capabilities for everyone; the routes then answer 404
(docs/api-contract.md "Sessions"). Users, groups and permissions are
registered read-only by ``silkroad.admin.accounts``.
"""

from __future__ import annotations

from dataclasses import replace

from faststudio import AuthenticatedUser, BackendCapabilities
from faststudio.contrib.auth import AuthModels, DatabaseAuthBackend
from starlette.requests import Request


class DemoAuthBackend:
    """Delegates sign-in to ``DatabaseAuthBackend`` and drops account management."""

    def __init__(self, models: AuthModels) -> None:
        self._inner = DatabaseAuthBackend(models, register_admins=False)
        self._capabilities = replace(
            self._inner.faststudio_capabilities,
            password_endpoints=False,  # POST /auth/password
            accounts=None,  # POST /models/{users}/items/{pk}/password
            session_revocation=None,  # POST /auth/sign-out-everywhere
            register_admins=None,  # read-only admins are registered by us
        )

    async def authenticate(
        self, request: Request, username: str, password: str
    ) -> AuthenticatedUser | None:
        return await self._inner.authenticate(request, username, password)

    async def get_user(self, request: Request, user_id: str) -> AuthenticatedUser | None:
        return await self._inner.get_user(request, user_id)

    @property
    def faststudio_capabilities(self) -> BackendCapabilities:
        return self._capabilities
