"""Write and export limits (FastStudio 1.1) and FastStudio's per-IP sign-in limit."""

from __future__ import annotations

from dataclasses import replace

import pytest
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from silkroad.settings import Settings
from tests.conftest import Client, client_at, demo_password, running, with_demo_accounts

#: A product that does not exist: the write is refused (404) but still counts.
MISSING = "/models/products/items/999999"


async def _sign_in(client: Client, username: str) -> None:
    assert (await client.login(username, demo_password(username))).status_code == 200


async def _write(client: Client) -> int:
    return (await client.send("PATCH", MISSING, {"stock": 1})).status_code


async def test_writes_get_429_per_client(
    settings: Settings, db: async_sessionmaker[AsyncSession]
) -> None:
    async with running(replace(settings, write_limit=2)) as app:
        await with_demo_accounts(app, db)
        first, second = client_at(app, "203.0.113.1"), client_at(app, "203.0.113.2")
        async with first.http, second.http:
            await _sign_in(first, "admin")
            await _sign_in(second, "admin")
            assert [await _write(first) for _ in range(2)] == [404, 404]
            response = await first.send("PATCH", MISSING, {"stock": 1})
            assert response.status_code == 429
            assert response.json()["error"]["code"] == "rate_limited"
            assert int(response.headers["retry-after"]) > 0
            assert await _write(second) == 404  # another address has its own budget
            assert (await first.get("/models/products/items")).status_code == 200  # reads pass
            assert (await first.send("POST", "/auth/logout")).status_code != 429


async def test_ipv6_clients_share_a_budget_per_64(
    settings: Settings, db: async_sessionmaker[AsyncSession]
) -> None:
    async with running(replace(settings, write_limit=1)) as app:
        await with_demo_accounts(app, db)
        first = client_at(app, "2001:db8:1:2::1")
        same = client_at(app, "2001:db8:1:2:ffff::9")
        other = client_at(app, "2001:db8:1:3::1")
        async with first.http, same.http, other.http:
            for client in (first, same, other):
                await _sign_in(client, "admin")
            assert await _write(first) == 404
            assert await _write(same) == 429
            assert await _write(other) == 404


async def test_requests_without_a_session_do_not_count(
    settings: Settings, db: async_sessionmaker[AsyncSession]
) -> None:
    async with running(replace(settings, write_limit=1)) as app:
        await with_demo_accounts(app, db)
        anonymous = client_at(app, "203.0.113.7")
        async with anonymous.http:
            await anonymous.get("/auth/me")
            for _ in range(3):
                assert (await anonymous.send("PATCH", MISSING, {"stock": 1})).status_code == 401
            assert (await anonymous.login("admin", demo_password("admin"))).status_code == 200
            assert await _write(anonymous) == 404


async def test_exports_have_their_own_budget(
    settings: Settings, db: async_sessionmaker[AsyncSession]
) -> None:
    async with running(replace(settings, export_limit=2)) as app:
        await with_demo_accounts(app, db)
        viewer = client_at(app, "203.0.113.9")
        async with viewer.http:
            await _sign_in(viewer, "viewer")
            path = "/models/orders/export"
            statuses = [
                (await viewer.get(path, params={"format": "csv"})).status_code for _ in range(3)
            ]
            assert statuses == [200, 200, 429]
            assert (await viewer.get("/models/orders/items")).status_code == 200


@pytest.mark.usefixtures("demo")
async def test_login_limit_is_per_ip(app: FastAPI) -> None:
    attacker, visitor = client_at(app, "198.51.100.7"), client_at(app, "198.51.100.8")
    async with attacker.http, visitor.http:
        statuses = [(await attacker.login("admin", "wrong-password")).status_code for _ in range(8)]
        assert 429 in statuses
        assert (await visitor.login("admin", "silkroad-admin")).status_code == 200
