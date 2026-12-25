"""Write rate limit (host middleware) and FastStudio's per-IP sign-in limit."""

from __future__ import annotations

import httpx
import pytest
from fastapi import FastAPI

from silkroad.ratelimit import WriteRateLimit, client_key
from silkroad.settings import Settings
from tests.conftest import Client


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


async def _ok(scope: object, receive: object, send: object) -> None:  # pragma: no cover
    raise AssertionError


def _limiter(limit: int = 3, window: int = 60, **kw: object) -> tuple[WriteRateLimit, Clock]:
    clock = Clock()
    return WriteRateLimit(_ok, limit=limit, window_seconds=window, clock=clock, **kw), clock  # type: ignore[arg-type]


def test_sliding_window() -> None:
    limiter, clock = _limiter()
    assert [limiter._retry_after("a") for _ in range(3)] == [None, None, None]
    assert limiter._retry_after("a") == 60
    assert limiter._retry_after("b") is None  # other clients are not affected
    clock.now += 61
    assert limiter._retry_after("a") is None


def test_memory_is_bounded() -> None:
    limiter, _ = _limiter(max_clients=2)
    for client in ("a", "b", "c"):
        limiter._retry_after(client)
    assert list(limiter._hits) == ["b", "c"]


def _client(app: FastAPI, ip: str) -> httpx.AsyncClient:
    transport = httpx.ASGITransport(app=app, client=(ip, 50000))
    return httpx.AsyncClient(transport=transport, base_url="https://testserver")


async def test_admin_writes_get_429_per_ip(settings: Settings, db: object) -> None:
    from dataclasses import replace

    from silkroad.app import create_app

    app = create_app(replace(settings, write_limit=2))
    async with (
        app.router.lifespan_context(app),
        _client(app, "203.0.113.1") as first,
        _client(app, "203.0.113.2") as second,
    ):
        statuses = [(await first.post("/admin/api/v1/auth/logout")).status_code for _ in range(3)]
        assert 429 not in statuses[:2]
        assert statuses[2] == 429
        response = await first.post("/admin/api/v1/auth/logout")
        assert response.json()["error"]["code"] == "rate_limited"
        assert int(response.headers["retry-after"]) > 0
        assert (await second.post("/admin/api/v1/auth/logout")).status_code != 429
        assert (await first.get("/admin/api/v1/auth/me")).status_code != 429  # reads pass
        assert (await first.post("/healthz")).status_code != 429  # outside the admin


@pytest.mark.usefixtures("demo")
async def test_login_limit_is_per_ip(app: FastAPI) -> None:
    async with _client(app, "198.51.100.7") as attacker, _client(app, "198.51.100.8") as visitor:
        a, v = Client(attacker), Client(visitor)
        statuses = [(await a.login("admin", "wrong-password")).status_code for _ in range(8)]
        assert 429 in statuses
        assert (await v.login("admin", "silkroad-admin")).status_code == 200


@pytest.mark.parametrize(
    ("first", "second", "same"),
    [
        ("2001:db8:1:2::1", "2001:db8:1:2:ffff::9", True),  # one /64, one budget
        ("2001:db8:1:2::1", "2001:db8:1:3::1", False),
        ("::ffff:203.0.113.5", "203.0.113.5", True),
        ("203.0.113.5", "203.0.113.6", False),
        ("not-an-ip", "not-an-ip", True),
    ],
)
def test_client_key(first: str, second: str, same: bool) -> None:
    assert (client_key(first) == client_key(second)) is same


async def test_exports_have_their_own_budget(settings: Settings, db: object) -> None:
    from dataclasses import replace

    from silkroad.app import create_app

    app = create_app(replace(settings, export_limit=2))
    async with app.router.lifespan_context(app), _client(app, "203.0.113.9") as visitor:
        path = "/admin/api/v1/models/orders/export"
        statuses = [
            (await visitor.get(path, params={"format": "xlsx"})).status_code for _ in range(3)
        ]
        assert 429 not in statuses[:2]
        assert statuses[2] == 429
        assert (await visitor.get("/admin/api/v1/models/orders/items")).status_code != 429
        assert (await visitor.post("/admin/api/v1/auth/logout")).status_code != 429
