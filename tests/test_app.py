"""The app shell: health check, admin mount and the account-management lockdown."""

from __future__ import annotations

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
