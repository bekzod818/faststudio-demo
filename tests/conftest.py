"""Shared fixtures: a PostgreSQL test database and an HTTP client per test.

Start the database first: docker compose -f compose.test.yaml up -d --wait
"""

from __future__ import annotations

import os
import secrets
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass

import httpx
import pytest
from fastapi import FastAPI
from faststudio import hash_password
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from silkroad.app import create_app
from silkroad.db import Base, auth, make_engine
from silkroad.settings import Settings

TEST_DATABASE_URL = os.environ.get(
    "SILKROAD_TEST_DATABASE_URL",
    "postgresql+asyncpg://silkroad:silkroad-test-only@127.0.0.1:55432/silkroad_test",
)
TEST_SECRET = secrets.token_urlsafe(48)
PASSWORD = "correct-horse-battery-staple"
API = "/admin/api/v1"


@pytest.fixture(scope="session")
def settings(tmp_path_factory: pytest.TempPathFactory) -> Settings:
    os.environ["FASTSTUDIO_SECRET_KEY"] = TEST_SECRET
    uploads = tmp_path_factory.mktemp("uploads")
    return Settings.from_env(
        {
            "FASTSTUDIO_SECRET_KEY": TEST_SECRET,
            "SILKROAD_DATABASE_URL": TEST_DATABASE_URL,
            "SILKROAD_UPLOADS_DIR": str(uploads),
        }
    )


@pytest.fixture(scope="session")
async def engine(settings: Settings) -> AsyncIterator[AsyncEngine]:
    engine = make_engine(settings.database_url)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    yield engine
    await engine.dispose()


@pytest.fixture
async def db(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    """A session maker on a database emptied before each test."""
    tables = ", ".join(f'"{t.name}"' for t in Base.metadata.sorted_tables)
    async with engine.begin() as conn:
        await conn.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
    return async_sessionmaker(engine, expire_on_commit=False)


@pytest.fixture
async def app(settings: Settings, db: async_sessionmaker[AsyncSession]) -> AsyncIterator[FastAPI]:
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        yield app


@dataclass
class Client:
    http: httpx.AsyncClient

    async def login(self, username: str, password: str = PASSWORD) -> httpx.Response:
        # With a session store the anonymous CSRF token comes with an API
        # response, not with the SPA's HTML (ADR-0017 §8-9); the SPA does this.
        await self.http.get(f"{API}/auth/me")
        return await self.http.post(
            f"{API}/auth/login",
            json={"username": username, "password": password},
            headers=self.csrf(),
        )

    def csrf(self) -> dict[str, str]:
        return {"X-FastStudio-CSRF": self.http.cookies.get("faststudio_csrftoken") or ""}

    async def get(self, path: str, **kw: object) -> httpx.Response:
        return await self.http.get(f"{API}{path}", **kw)  # type: ignore[arg-type]

    async def send(self, method: str, path: str, json: object = None) -> httpx.Response:
        return await self.http.request(method, f"{API}{path}", json=json, headers=self.csrf())


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[Client]:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="https://testserver") as http:
        yield Client(http)


async def create_user(
    db: async_sessionmaker[AsyncSession], username: str, *, superuser: bool = False
) -> int:
    async with db() as session, session.begin():
        user = auth.user(
            username=username,
            email=f"{username}@example.test",
            password_hash=hash_password(PASSWORD),
            is_active=True,
            is_superuser=superuser,
        )
        session.add(user)
        await session.flush()
        return int(user.id)


@pytest.fixture
async def demo(client: Client, db: async_sessionmaker[AsyncSession]) -> dict[str, int]:
    """Groups and the three demo accounts (permission rows synced by one request)."""
    from silkroad.access import bootstrap_access

    await client.get("/auth/me")
    return await bootstrap_access(db)


def demo_password(username: str) -> str:
    from silkroad.access import DEMO_ACCOUNTS

    return next(a.password for a in DEMO_ACCOUNTS if a.username == username)


@asynccontextmanager
async def running(settings: Settings) -> AsyncIterator[FastAPI]:
    """An app built from other settings than the ``app`` fixture's."""
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        yield app


def client_at(app: FastAPI, ip: str) -> Client:
    """A client whose requests come from ``ip`` (as uvicorn sets it behind Caddy)."""
    transport = httpx.ASGITransport(app=app, client=(ip, 50000))
    return Client(httpx.AsyncClient(transport=transport, base_url="https://testserver"))


async def with_demo_accounts(app: FastAPI, db: async_sessionmaker[AsyncSession]) -> dict[str, int]:
    """The ``demo`` fixture's accounts, for an app from ``running``."""
    from silkroad.access import bootstrap_access

    probe = client_at(app, "192.0.2.1")
    async with probe.http:
        await probe.get("/auth/me")
    return await bootstrap_access(db)
