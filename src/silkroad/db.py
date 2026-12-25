"""Declarative base, FastStudio's contrib tables and the engine factory."""

from __future__ import annotations

import asyncio

import asyncpg
from faststudio.contrib.audit import AuditModels
from faststudio.contrib.auth import AuthModels
from faststudio.contrib.sessions import SessionModels
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass


#: faststudio_user, faststudio_group, faststudio_permission and their links.
auth = AuthModels(Base)
#: faststudio_audit_event (ADR-0016).
audit = AuditModels(Base)
#: faststudio_session: the server-side session store (ADR-0017).
sessions = SessionModels(Base)

#: What PostgreSQL answers while the reset swaps databases (docs/reset.md):
#: the database does not exist yet, or does not accept connections yet.
SWAP_SQLSTATES = frozenset({"3D000", "55000", "57P03"})
CONNECT_ATTEMPTS = 40
CONNECT_DELAY = 0.1


def make_engine(url: str) -> AsyncEngine:
    """An engine that rides out the reset's database swap.

    New connections retry for up to ~4 s on the swap's errors, so a visitor's
    request waits instead of failing; pooled connections that the swap ended
    are replaced by ``pool_pre_ping``.
    """
    parsed = make_url(url)

    async def connect() -> asyncpg.Connection:
        for attempt in range(CONNECT_ATTEMPTS):
            try:
                return await asyncpg.connect(
                    user=parsed.username,
                    password=parsed.password,
                    host=parsed.host,
                    port=parsed.port or 5432,
                    database=parsed.database,
                )
            except asyncpg.PostgresError as exc:
                if exc.sqlstate not in SWAP_SQLSTATES or attempt == CONNECT_ATTEMPTS - 1:
                    raise
            await asyncio.sleep(CONNECT_DELAY)
        raise AssertionError("unreachable")  # pragma: no cover

    return create_async_engine(url, async_creator=connect, pool_pre_ping=True, hide_parameters=True)


def make_session_maker(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)
