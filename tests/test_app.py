"""The app shell: health check, admin mount and the account-management lockdown."""

from __future__ import annotations

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from tests.conftest import Client, create_user


async def test_healthz(client: Client) -> None:
    response = await client.http.get("/healthz")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


async def test_admin_spa_is_served(client: Client) -> None:
    response = await client.http.get("/admin/")
    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]


async def test_no_openapi_docs(client: Client) -> None:
    for path in ("/docs", "/redoc", "/openapi.json"):
        assert (await client.http.get(path)).status_code == 404


async def test_login_and_wrong_password(
    client: Client, db: async_sessionmaker[AsyncSession]
) -> None:
    await create_user(db, "root", superuser=True)
    assert (await client.login("root", "wrong-password")).status_code == 401
    assert (await client.login("root")).status_code == 200


@pytest.mark.parametrize(
    ("path", "body"),
    [
        ("/auth/password", {"current_password": "x", "new_password": "y" * 20}),
        ("/auth/sign-out-everywhere", None),
    ],
)
async def test_account_endpoints_are_off(
    client: Client, db: async_sessionmaker[AsyncSession], path: str, body: object
) -> None:
    await create_user(db, "root", superuser=True)
    await client.login("root")
    assert (await client.send("POST", path, body)).status_code == 404


async def test_meta_reports_capabilities_off(
    client: Client, db: async_sessionmaker[AsyncSession]
) -> None:
    await create_user(db, "root", superuser=True)
    await client.login("root")
    capabilities = (await client.get("/meta")).json()["capabilities"]
    assert capabilities["sign_out_everywhere"] is False
    assert capabilities["change_password"] is False
