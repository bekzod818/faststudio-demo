"""Build the seeded snapshot and restore it every 30 minutes (docs/reset.md).

``init`` (once per deployment, or to refresh the snapshot):

1. create ``<db>_template``, migrate it, seed it, grant the app role its
   table rights, and lock it (``IS_TEMPLATE``, no connections);
2. run ``reset``.

``reset``:

1. ``CREATE DATABASE <db>_next TEMPLATE <db>_template`` while the live
   database keeps serving;
2. shift every seeded date by ``now - anchor`` inside ``<db>_next`` so the
   last twelve months end today;
3. swap: refuse new connections to ``<db>``, end its sessions, rename it to
   ``<db>_old``, rename ``<db>_next`` to ``<db>``, drop ``<db>_old``. This
   takes milliseconds; the app's connections retry meanwhile
   (``silkroad.db.make_engine``), so visitors see the old data or the new
   data, never a mix;
4. make the live upload directory match the seed copy (extra files deleted,
   missing ones copied back), then drop FastStudio's upload quota count so
   it recounts the restored files.

Sessions and the audit log live in the database, so the swap also signs
everyone out and empties the log.

``loop`` runs ``reset`` at every multiple of the interval on the wall clock
(:00 and :30 by default).
"""

from __future__ import annotations

import argparse
import asyncio
import fcntl
import filecmp
import logging
import os
import re
import shutil
import time
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.engine import URL, make_url
from sqlalchemy.ext.asyncio import AsyncConnection, create_async_engine

from silkroad.app import create_app
from silkroad.db import make_engine, make_session_maker
from silkroad.schedule import next_run
from silkroad.seed import FULL, SEED_VERSION, SMALL, Scale, seed, sync_permissions
from silkroad.settings import Settings, SettingsError

log = logging.getLogger("silkroad.reset")
_ALEMBIC_INI = Path(__file__).resolve().parents[2] / "alembic.ini"
_IDENTIFIER = re.compile(r"^[a-z_][a-z0-9_]{0,40}$")
_NAME = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")

#: (table, timestamp columns) moved by ``now - anchor`` on every reset.
SHIFTED_TIMESTAMPS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("sellers", ("created_at",)),
    ("products", ("created_at", "published_at")),
    ("customers", ("created_at",)),
    ("orders", ("created_at",)),
    ("reviews", ("created_at",)),
)
SHIFTED_DATES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("promotions", ("valid_from", "valid_to")),
)


@dataclass(frozen=True)
class ResetSettings:
    """Where the reset job connects and what it restores (environment only)."""

    admin_url: URL  # a role with CREATEDB and pg_signal_backend; maintenance database
    database: str  # the live database name; also <name>_template/_next/_old
    app_role: str  # the role the app connects as (no CREATEDB)
    uploads_dir: Path
    seed_uploads_dir: Path
    interval_minutes: int

    @classmethod
    def from_env(cls, env: dict[str, str] | None = None) -> ResetSettings:
        env = dict(os.environ) if env is None else env
        raw = env.get("SILKROAD_RESET_ADMIN_URL", "")
        if not raw.startswith("postgresql+asyncpg://"):
            raise SettingsError("SILKROAD_RESET_ADMIN_URL must be a postgresql+asyncpg:// URL")
        database = env.get("SILKROAD_DATABASE_NAME", "silkroad")
        app_role = env.get("SILKROAD_APP_ROLE", "silkroad_app")
        for name, value in (("SILKROAD_DATABASE_NAME", database), ("SILKROAD_APP_ROLE", app_role)):
            if not _IDENTIFIER.fullmatch(value):
                raise SettingsError(f"{name} must be a lowercase SQL identifier")
        return cls(
            admin_url=make_url(raw),
            database=database,
            app_role=app_role,
            uploads_dir=Path(env.get("SILKROAD_UPLOADS_DIR") or "/data/uploads"),
            seed_uploads_dir=Path(env.get("SILKROAD_SEED_UPLOADS_DIR") or "/data/seed-uploads"),
            interval_minutes=int(env.get("SILKROAD_RESET_INTERVAL_MINUTES") or 30),
        )

    def url(self, database: str) -> str:
        return self.admin_url.set(database=database).render_as_string(hide_password=False)

    @property
    def template(self) -> str:
        return f"{self.database}_template"


async def _maintenance(settings: ResetSettings) -> AsyncConnection:
    engine = create_async_engine(
        settings.admin_url.render_as_string(hide_password=False),
        isolation_level="AUTOCOMMIT",
        pool_size=1,
    )
    return await engine.connect()


async def _close(conn: AsyncConnection) -> None:
    engine = conn.engine
    await conn.close()
    await engine.dispose()


def _q(name: str) -> str:
    """Quote a database or role name; only [a-z0-9_] names are accepted."""
    if not _NAME.fullmatch(name):
        raise ValueError(f"unexpected identifier {name!r}")
    return f'"{name}"'


async def _exists(conn: AsyncConnection, name: str) -> bool:
    found = await conn.scalar(text("SELECT 1 FROM pg_database WHERE datname = :n"), {"n": name})
    return found is not None


_STAMP = re.compile(r"^silkroad [0-9a-z_]{1,32} seed [0-9]{1,6}$")


def build_stamp() -> str:
    """What a template was built from: the schema revision and the seed version."""
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    head = ScriptDirectory.from_config(Config(str(_ALEMBIC_INI))).get_current_head()
    stamp = f"silkroad {head} seed {SEED_VERSION}"
    if not _STAMP.match(stamp):  # pragma: no cover - revision ids are ours
        raise ValueError(f"unexpected build stamp {stamp!r}")
    return stamp


async def _is_current_template(conn: AsyncConnection, name: str, stamp: str) -> bool:
    """Complete (``init`` locks it last) and built from this code's schema and seed."""
    row = (
        await conn.execute(
            text(
                "SELECT datistemplate, shobj_description(oid, 'pg_database') "
                "FROM pg_database WHERE datname = :n"
            ),
            {"n": name},
        )
    ).first()
    return row is not None and row[0] is True and row[1] == stamp


async def _drop(conn: AsyncConnection, name: str) -> None:
    if await _exists(conn, name):
        await conn.execute(text(f"ALTER DATABASE {_q(name)} WITH IS_TEMPLATE false"))
        await conn.execute(text(f"DROP DATABASE {_q(name)} WITH (FORCE)"))


# ------------------------------------------------------------------ init


def _migrate(url: str) -> None:
    from alembic import command
    from alembic.config import Config

    config = Config(str(_ALEMBIC_INI))
    config.attributes["url"] = url
    config.attributes["configure_logger"] = False
    command.upgrade(config, "head")


async def _grant(settings: ResetSettings, database: str) -> None:
    engine = create_async_engine(settings.url(database), isolation_level="AUTOCOMMIT")
    role = _q(settings.app_role)
    async with engine.connect() as conn:
        await conn.execute(text(f"GRANT CONNECT ON DATABASE {_q(database)} TO {role}"))
        await conn.execute(text(f"GRANT USAGE ON SCHEMA public TO {role}"))
        await conn.execute(
            text(f"GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {role}")
        )
        await conn.execute(text(f"GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO {role}"))
    await engine.dispose()


def _empty(directory: Path) -> None:
    """Delete everything inside ``directory`` (it may be a volume's mount point)."""
    if not directory.exists():
        return
    for child in directory.iterdir():
        if child.is_dir() and not child.is_symlink():
            shutil.rmtree(child)
        else:
            child.unlink()


async def init(
    settings: ResetSettings,
    app_settings: Settings,
    *,
    scale: Scale = FULL,
    if_missing: bool = False,
) -> None:
    """(Re)build the template database and the seed uploads, then reset once.

    With ``if_missing`` a complete template built from this code's schema and
    seed (its build stamp) is kept, as on a container restart; a half-built
    or outdated one is rebuilt.
    """
    stamp = await asyncio.to_thread(build_stamp)
    conn = await _maintenance(settings)
    try:
        keep = if_missing and await _is_current_template(conn, settings.template, stamp)
        if not keep:
            await _drop(conn, settings.template)
            await conn.execute(text(f"CREATE DATABASE {_q(settings.template)}"))
    finally:
        await _close(conn)
    if keep:
        log.info("template %s is current (%s); skipping the seed", settings.template, stamp)
        await reset(settings)
        return
    url = settings.url(settings.template)
    await asyncio.to_thread(_migrate, url)
    await asyncio.to_thread(_empty, settings.seed_uploads_dir)
    app = create_app(replace(app_settings, database_url=url, uploads_dir=settings.uploads_dir))
    await sync_permissions(app)
    engine = make_engine(url)
    try:
        await seed(make_session_maker(engine), settings.seed_uploads_dir, scale=scale)
    finally:
        await engine.dispose()
    await _grant(settings, settings.template)
    conn = await _maintenance(settings)
    try:
        locked = "WITH IS_TEMPLATE true ALLOW_CONNECTIONS false"
        # The stamp is checked against _STAMP, so it is safe as a literal.
        await conn.execute(text(f"COMMENT ON DATABASE {_q(settings.template)} IS '{stamp}'"))
        await conn.execute(text(f"ALTER DATABASE {_q(settings.template)} {locked}"))
    finally:
        await _close(conn)
    await reset(settings)


# ----------------------------------------------------------------- reset


async def _shift_dates(settings: ResetSettings, database: str, now: datetime) -> timedelta:
    engine = create_async_engine(settings.url(database))
    async with engine.begin() as conn:
        anchor = await conn.scalar(text("SELECT anchor_at FROM silkroad_snapshot WHERE id = 1"))
        if anchor is None:
            raise RuntimeError("the snapshot has no anchor row")
        delta: timedelta = now - anchor
        for table, columns in SHIFTED_TIMESTAMPS:
            sets = ", ".join(f"{c} = {c} + :delta" for c in columns)
            await conn.execute(text(f"UPDATE {table} SET {sets}"), {"delta": delta})  # noqa: S608
        for table, columns in SHIFTED_DATES:
            sets = ", ".join(f"{c} = {c} + CAST(:days AS integer)" for c in columns)
            await conn.execute(text(f"UPDATE {table} SET {sets}"), {"days": delta.days})  # noqa: S608
        await conn.execute(
            text("UPDATE silkroad_snapshot SET anchor_at = :now WHERE id = 1"), {"now": now}
        )
    await engine.dispose()
    return delta


async def _swap(conn: AsyncConnection, live: str, nxt: str, old: str) -> None:
    await _drop(conn, old)
    if await _exists(conn, live):
        await conn.execute(text(f"ALTER DATABASE {_q(live)} WITH ALLOW_CONNECTIONS false"))
        await conn.execute(
            text(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                "WHERE datname = :n AND pid <> pg_backend_pid()"
            ),
            {"n": live},
        )
        await conn.execute(text(f"ALTER DATABASE {_q(live)} RENAME TO {_q(old)}"))
    await conn.execute(text(f"ALTER DATABASE {_q(nxt)} RENAME TO {_q(live)}"))
    await _drop(conn, old)


#: FastStudio's upload quota files at the root of the upload directory
#: (docs/configuration.md "Upload quota" in FastStudio 1.1): the count, and the
#: lock every change of the count takes (``flock``).
QUOTA_COUNT = ".faststudio-usage"
QUOTA_LOCK = ".faststudio-quota.lock"


def _quota_file(relative: Path) -> bool:
    """FastStudio's quota files (the count, its temporary copies, the lock)."""
    return len(relative.parts) == 1 and relative.name.startswith(".faststudio-")


def _drop_quota_count(target: Path) -> None:
    """Make FastStudio recount the files: delete the count under its lock.

    FastStudio rebuilds a missing count from the files on disk. Deleting it
    is the documented way to resync after files changed outside FastStudio;
    holding the lock means no upload is reading or writing the count meanwhile.
    Temporary copies of the count (``.faststudio-usage.tmp-*``) exist only
    while FastStudio holds the lock, so any found here are crash leftovers.
    """
    if not (target / QUOTA_LOCK).exists() and not (target / QUOTA_COUNT).exists():
        return  # the quota has not been used yet: nothing to recount
    fd = os.open(target / QUOTA_LOCK, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)  # FastStudio holds it for one count update only
        (target / QUOTA_COUNT).unlink(missing_ok=True)
        for leftover in target.glob(f"{QUOTA_COUNT}.tmp-*"):
            leftover.unlink(missing_ok=True)
    finally:
        os.close(fd)  # releases the lock


def sync_tree(source: Path, target: Path) -> tuple[int, int]:
    """Make ``target`` hold exactly ``source``'s files; return (copied, deleted).

    FastStudio's quota files are left alone while the files change; at the
    end the count is dropped so the quota counts exactly what is left.
    """
    target.mkdir(parents=True, exist_ok=True)
    copied = deleted = 0
    wanted = {p.relative_to(source) for p in source.rglob("*") if p.is_file()}
    for path in sorted(target.rglob("*"), reverse=True):
        relative = path.relative_to(target)
        if _quota_file(relative) and not path.is_symlink():
            continue
        if path.is_symlink() or (path.is_file() and relative not in wanted):
            path.unlink()
            deleted += 1
        elif path.is_dir() and not any(path.iterdir()):
            path.rmdir()
    for relative in sorted(wanted):
        src, dst = source / relative, target / relative
        if not dst.is_file() or not filecmp.cmp(src, dst, shallow=False):
            dst.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            copied += 1
    _drop_quota_count(target)
    return copied, deleted


async def reset(settings: ResetSettings, *, now: datetime | None = None) -> None:
    started = time.perf_counter()
    now = now or datetime.now(UTC)
    live, nxt, old = settings.database, f"{settings.database}_next", f"{settings.database}_old"
    conn = await _maintenance(settings)
    try:
        await _drop(conn, nxt)
        await conn.execute(text(f"CREATE DATABASE {_q(nxt)} TEMPLATE {_q(settings.template)}"))
        await conn.execute(text(f"ALTER DATABASE {_q(nxt)} WITH ALLOW_CONNECTIONS true"))
        delta = await _shift_dates(settings, nxt, now)
        swap_started = time.perf_counter()
        await _swap(conn, live, nxt, old)
        swap_ms = (time.perf_counter() - swap_started) * 1000
    finally:
        await _close(conn)
    copied, deleted = await asyncio.to_thread(
        sync_tree, settings.seed_uploads_dir, settings.uploads_dir
    )
    log.info(
        "reset done in %.2f s (swap %.0f ms, dates +%s, uploads +%d -%d)",
        time.perf_counter() - started,
        swap_ms,
        delta,
        copied,
        deleted,
    )


async def loop(settings: ResetSettings) -> None:  # pragma: no cover - runs forever
    while True:
        now = datetime.now(UTC)
        await asyncio.sleep((next_run(now, settings.interval_minutes) - now).total_seconds())
        try:
            await reset(settings)
        except Exception:
            log.exception("reset failed; the live database is unchanged or already swapped")


def main(argv: Sequence[str] | None = None) -> None:  # pragma: no cover - thin CLI
    parser = argparse.ArgumentParser(prog="python -m silkroad.reset")
    parser.add_argument("command", choices=("init", "reset", "loop"))
    parser.add_argument("--scale", choices=("full", "small"), default="full")
    parser.add_argument("--if-missing", action="store_true", help="keep an existing template")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    settings = ResetSettings.from_env()
    if args.command == "init":
        scale = SMALL if args.scale == "small" else FULL
        asyncio.run(init(settings, Settings.from_env(), scale=scale, if_missing=args.if_missing))
    elif args.command == "reset":
        asyncio.run(reset(settings))
    else:
        asyncio.run(loop(settings))


if __name__ == "__main__":  # pragma: no cover
    main()
