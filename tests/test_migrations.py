"""Alembic migrations build exactly the models' schema and can be undone."""

from __future__ import annotations

import asyncio
import os
import subprocess
import sys

import pytest
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine

from tests.conftest import TEST_DATABASE_URL

SCRATCH = "silkroad_migrations"


async def _recreate(name: str) -> None:
    engine = create_async_engine(TEST_DATABASE_URL, isolation_level="AUTOCOMMIT")
    async with engine.connect() as conn:
        await conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        await conn.execute(text(f'CREATE DATABASE "{name}"'))
    await engine.dispose()


@pytest.fixture
def scratch_url() -> str:
    asyncio.run(_recreate(SCRATCH))
    return make_url(TEST_DATABASE_URL).set(database=SCRATCH).render_as_string(hide_password=False)


def _alembic(url: str, *args: str) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "SILKROAD_DATABASE_URL": url}
    return subprocess.run(  # noqa: S603
        [sys.executable, "-m", "alembic", *args],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def test_upgrade_matches_models_and_downgrades(scratch_url: str) -> None:
    upgrade = _alembic(scratch_url, "upgrade", "head")
    assert upgrade.returncode == 0, upgrade.stderr
    check = _alembic(scratch_url, "check")
    assert check.returncode == 0, check.stdout + check.stderr
    downgrade = _alembic(scratch_url, "downgrade", "base")
    assert downgrade.returncode == 0, downgrade.stderr
