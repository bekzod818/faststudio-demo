"""Declarative base, FastStudio's contrib tables and the engine factory."""

from __future__ import annotations

from faststudio.contrib.audit import AuditModels
from faststudio.contrib.auth import AuthModels
from faststudio.contrib.sessions import SessionModels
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


def make_engine(url: str) -> AsyncEngine:
    """An engine that survives the reset's database swap (pre-ping reconnects)."""
    return create_async_engine(url, pool_pre_ping=True, hide_parameters=True)


def make_session_maker(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)
