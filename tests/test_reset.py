"""The reset: template build, date shift, restore, least privilege and atomicity."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import asyncpg
import pytest
from faststudio.storage import LocalStorage, StorageFull
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from silkroad.db import make_engine
from silkroad.reset import ResetSettings, build_stamp, init, reset, sync_tree
from silkroad.schedule import next_run
from silkroad.seed import SMALL
from silkroad.settings import Settings, SettingsError
from tests.conftest import TEST_DATABASE_URL

APP_ROLE = "silkroad_app_test"
APP_PASSWORD = "app-test-only"
LIVE = "silkroad_rt"


def _url(database: str, *, user: str | None = None, password: str | None = None) -> str:
    url = make_url(TEST_DATABASE_URL).set(database=database)
    if user:
        url = url.set(username=user, password=password)
    return url.render_as_string(hide_password=False)


async def _admin_sql(*statements: str) -> None:
    engine = create_async_engine(_url("postgres"), isolation_level="AUTOCOMMIT")
    async with engine.connect() as conn:
        for statement in statements:
            await conn.execute(text(statement))
    await engine.dispose()


@pytest.fixture(scope="module")
async def built(settings: Settings, tmp_path_factory: pytest.TempPathFactory) -> ResetSettings:
    await _admin_sql(
        f"DO $$ BEGIN IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = '{APP_ROLE}') THEN "
        f"CREATE ROLE {APP_ROLE} LOGIN PASSWORD '{APP_PASSWORD}' NOCREATEDB; END IF; END $$"
    )
    reset_settings = ResetSettings(
        admin_url=make_url(_url("postgres")),
        database=LIVE,
        app_role=APP_ROLE,
        uploads_dir=tmp_path_factory.mktemp("live-uploads"),
        seed_uploads_dir=tmp_path_factory.mktemp("seed-root") / "seed",
        interval_minutes=30,
    )
    await init(reset_settings, settings, scale=SMALL)
    return reset_settings


def _app_engine() -> AsyncEngine:
    return make_engine(_url(LIVE, user=APP_ROLE, password=APP_PASSWORD))


async def _scalar(engine: AsyncEngine, sql: str) -> object:
    async with engine.connect() as conn:
        return await conn.scalar(text(sql))


async def test_template_is_locked_and_live_exists(built: ResetSettings) -> None:
    engine = create_async_engine(_url("postgres"))
    async with engine.connect() as conn:
        rows = await conn.execute(
            text(
                "SELECT datname, datistemplate, datallowconn FROM pg_database "
                "WHERE datname LIKE 'silkroad_rt%' ORDER BY 1"
            )
        )
        assert [tuple(r) for r in rows] == [
            (LIVE, False, True),
            (f"{LIVE}_template", True, False),
        ]
    await engine.dispose()


async def test_app_role_reads_writes_but_cannot_create_databases(built: ResetSettings) -> None:
    engine = _app_engine()
    assert await _scalar(engine, "SELECT count(*) FROM products") == SMALL.products
    async with engine.begin() as conn:
        await conn.execute(text("UPDATE products SET stock = stock WHERE id = 1"))
    with pytest.raises(DBAPIError):
        async with engine.connect() as conn:
            await conn.execute(text("CREATE TABLE intruder (id int)"))
    await engine.dispose()
    server = make_url(TEST_DATABASE_URL)
    conn = await asyncpg.connect(
        user=APP_ROLE, password=APP_PASSWORD, host=server.host, port=server.port, database=LIVE
    )
    try:
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            await conn.execute("CREATE DATABASE intruder")
    finally:
        await conn.close()


async def test_dates_end_today(built: ResetSettings) -> None:
    engine = _app_engine()
    latest = await _scalar(engine, "SELECT max(created_at) FROM orders")
    anchor = await _scalar(engine, "SELECT anchor_at FROM silkroad_snapshot")
    await engine.dispose()
    now = datetime.now(UTC)
    assert isinstance(latest, datetime)
    assert isinstance(anchor, datetime)
    assert now - timedelta(days=3) < latest <= now + timedelta(minutes=1)
    assert abs(anchor - now) < timedelta(minutes=5)


async def test_reset_restores_data_uploads_and_sessions(built: ResetSettings) -> None:
    engine = _app_engine()
    async with engine.begin() as conn:
        await conn.execute(text("DELETE FROM reviews"))
        await conn.execute(text("UPDATE products SET name = 'Vandalized'"))
        await conn.execute(
            text(
                "INSERT INTO faststudio_session (token_hash, session_id, account_id, "
                "auth_version, created_at, seen, expires_at) "
                "VALUES ('h', 's', '1', 'v', 0, 0, 9999999999)"
            )
        )
    await engine.dispose()
    extra = built.uploads_dir / ("f" * 32) / "visitor.png"
    extra.parent.mkdir()
    extra.write_bytes(b"visitor upload")
    seeded = next(p for p in built.uploads_dir.rglob("*.png") if p != extra)
    seeded.unlink()

    await reset(built)

    engine = _app_engine()
    assert await _scalar(engine, "SELECT count(*) FROM reviews") == SMALL.reviews
    assert await _scalar(engine, "SELECT count(*) FROM products WHERE name = 'Vandalized'") == 0
    assert await _scalar(engine, "SELECT count(*) FROM faststudio_session") == 0
    await engine.dispose()
    assert not extra.exists()
    assert seeded.is_file()


async def test_readers_see_old_or_new_never_a_mix(built: ResetSettings) -> None:
    engine = _app_engine()
    async with engine.begin() as conn:
        await conn.execute(text("DELETE FROM order_items WHERE order_id <= 10"))
        await conn.execute(text("DELETE FROM orders WHERE id <= 10"))
    seen: list[tuple[int, int]] = []
    errors: list[BaseException] = []
    done = asyncio.Event()

    async def reader() -> None:
        while not done.is_set():
            try:
                async with engine.connect() as conn:
                    row = (
                        await conn.execute(
                            text(
                                "SELECT (SELECT count(*) FROM orders), "
                                "(SELECT count(DISTINCT order_id) FROM order_items)"
                            )
                        )
                    ).one()
                    seen.append((int(row[0]), int(row[1])))
            except DBAPIError as exc:  # an in-flight query ended by the swap
                errors.append(exc)
            await asyncio.sleep(0.005)

    task = asyncio.create_task(reader())
    await asyncio.sleep(0.1)
    await reset(built)
    await asyncio.sleep(0.2)
    done.set()
    await task
    await engine.dispose()
    assert set(seen) <= {(SMALL.orders - 10, SMALL.orders - 10), (SMALL.orders, SMALL.orders)}
    assert (SMALL.orders - 10, SMALL.orders - 10) in seen
    assert seen[-1] == (SMALL.orders, SMALL.orders)
    assert len(errors) <= 1, errors


def test_next_run_is_on_the_wall_clock() -> None:
    at = datetime(2026, 12, 25, 10, 14, 59, tzinfo=UTC)
    assert next_run(at, 30) == datetime(2026, 12, 25, 10, 30, tzinfo=UTC)
    assert next_run(at.replace(minute=30, second=0), 30) == datetime(
        2026, 12, 25, 11, 0, tzinfo=UTC
    )
    assert next_run(at.replace(hour=23, minute=59), 30) == datetime(2026, 12, 26, tzinfo=UTC)


def test_sync_tree(tmp_path: Path) -> None:
    source, target = tmp_path / "seed", tmp_path / "live"
    (source / "a").mkdir(parents=True)
    (source / "a" / "one.png").write_bytes(b"1")
    (target / "b").mkdir(parents=True)
    (target / "b" / "extra.png").write_bytes(b"x")
    (target / "link").symlink_to(source / "a" / "one.png")
    assert sync_tree(source, target) == (1, 2)
    assert sorted(str(p.relative_to(target)) for p in target.rglob("*")) == ["a", "a/one.png"]
    assert sync_tree(source, target) == (0, 0)


def test_sync_tree_keeps_the_quota_lock_and_drops_the_count(tmp_path: Path) -> None:
    source, target = tmp_path / "seed", tmp_path / "live"
    (source / "a").mkdir(parents=True)
    (source / "a" / "one.png").write_bytes(b"1")
    target.mkdir()
    (target / ".faststudio-quota.lock").write_bytes(b"")
    (target / ".faststudio-usage").write_text("999999\n")
    assert sync_tree(source, target) == (1, 0)
    names = sorted(str(p.relative_to(target)) for p in target.rglob("*"))
    assert names == [".faststudio-quota.lock", "a", "a/one.png"]


def test_sync_tree_removes_leftover_count_copies(tmp_path: Path) -> None:
    source, target = tmp_path / "seed", tmp_path / "live"
    source.mkdir()
    target.mkdir()
    (target / ".faststudio-quota.lock").write_bytes(b"")
    (target / ".faststudio-usage.tmp-0123456789abcdef").write_text("5\n")  # a crash leftover
    sync_tree(source, target)
    assert sorted(p.name for p in target.iterdir()) == [".faststudio-quota.lock"]


async def _chunks(data: bytes) -> AsyncIterator[bytes]:
    yield data


async def test_quota_counts_exactly_the_files_after_a_sync(tmp_path: Path) -> None:
    """A deleted upload no longer counts once the reset has restored the tree."""
    source, target = tmp_path / "seed", tmp_path / "live"
    (source / "a").mkdir(parents=True)
    (source / "a" / "seed.png").write_bytes(b"s" * 40)
    sync_tree(source, target)
    storage = LocalStorage(target, quota_bytes=100)
    await storage.save("b" * 32 + "/upload.png", _chunks(b"u" * 60))  # 100 of 100 used
    with pytest.raises(StorageFull):
        await storage.save("c" * 32 + "/more.png", _chunks(b"m"))
    sync_tree(source, target)  # the reset removes the upload behind FastStudio's back
    await storage.save("d" * 32 + "/again.png", _chunks(b"g" * 60))


@pytest.mark.parametrize(
    "env",
    [
        {},
        {"SILKROAD_RESET_ADMIN_URL": "postgresql://x@y/z"},
        {"SILKROAD_RESET_ADMIN_URL": "postgresql+asyncpg://x@y/z", "SILKROAD_DATABASE_NAME": "x;y"},
        {"SILKROAD_RESET_ADMIN_URL": "postgresql+asyncpg://x@y/z", "SILKROAD_APP_ROLE": 'a"b'},
    ],
)
def test_reset_settings_are_validated(env: dict[str, str]) -> None:
    with pytest.raises(SettingsError):
        ResetSettings.from_env(env)


async def test_init_if_missing_keeps_the_template(built: ResetSettings, settings: Settings) -> None:
    before = {p: p.stat().st_mtime_ns for p in built.seed_uploads_dir.rglob("*.png")}
    engine = _app_engine()
    async with engine.begin() as conn:
        await conn.execute(text("DELETE FROM reviews"))
    await init(built, settings, scale=SMALL, if_missing=True)
    assert await _scalar(engine, "SELECT count(*) FROM reviews") == SMALL.reviews
    await engine.dispose()
    after = {p: p.stat().st_mtime_ns for p in built.seed_uploads_dir.rglob("*.png")}
    assert after == before  # not re-seeded


async def test_init_if_missing_rebuilds_a_half_built_template(
    built: ResetSettings, settings: Settings
) -> None:
    await _admin_sql(
        f"ALTER DATABASE {LIVE}_template WITH IS_TEMPLATE false ALLOW_CONNECTIONS true",
        f"DROP DATABASE {LIVE}_template WITH (FORCE)",
        f"CREATE DATABASE {LIVE}_template",
    )
    await init(built, settings, scale=SMALL, if_missing=True)
    engine = _app_engine()
    assert await _scalar(engine, "SELECT count(*) FROM orders") == SMALL.orders
    await engine.dispose()


async def test_init_if_missing_rebuilds_an_outdated_template(
    built: ResetSettings, settings: Settings
) -> None:
    before = {p: p.stat().st_mtime_ns for p in built.seed_uploads_dir.rglob("*.png")}
    await _admin_sql(f"COMMENT ON DATABASE {LIVE}_template IS 'silkroad 0001 seed 1'")
    await init(built, settings, scale=SMALL, if_missing=True)
    after = {p: p.stat().st_mtime_ns for p in built.seed_uploads_dir.rglob("*.png")}
    assert after.keys() == before.keys()
    assert all(after[p] != before[p] for p in before)  # re-seeded
    assert build_stamp().startswith("silkroad 0004 seed ")
    await init(built, settings, scale=SMALL, if_missing=True)  # now current: kept
    assert {p: p.stat().st_mtime_ns for p in built.seed_uploads_dir.rglob("*.png")} == after
