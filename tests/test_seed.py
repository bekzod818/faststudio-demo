"""The seed is deterministic, consistent and refuses a database that has data."""

from __future__ import annotations

import hashlib
from collections.abc import AsyncIterator
from dataclasses import replace
from pathlib import Path

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from silkroad.access import DOMAIN
from silkroad.app import create_app
from silkroad.db import Base, auth, make_engine, make_session_maker
from silkroad.models import Customer, Order, OrderItem, Seller
from silkroad.seed import DEMO_SELLER_SHOPS, SEED_VERSION, SMALL, seed, sync_permissions
from silkroad.settings import Settings
from tests.conftest import TEST_DATABASE_URL


async def _fresh(name: str) -> AsyncEngine:
    admin = create_async_engine(TEST_DATABASE_URL, isolation_level="AUTOCOMMIT")
    async with admin.connect() as conn:
        await conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        await conn.execute(text(f'CREATE DATABASE "{name}"'))
    await admin.dispose()
    url = make_url(TEST_DATABASE_URL).set(database=name).render_as_string(hide_password=False)
    engine = make_engine(url)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    return engine


async def _seeded(settings: Settings, name: str, uploads: Path) -> AsyncEngine:
    engine = await _fresh(name)
    url = engine.url.render_as_string(hide_password=False)
    await sync_permissions(create_app(replace(settings, database_url=url, uploads_dir=uploads)))
    await seed(make_session_maker(engine), uploads, scale=SMALL)
    return engine


@pytest.fixture(scope="module")
async def seeded(
    settings: Settings, tmp_path_factory: pytest.TempPathFactory
) -> AsyncIterator[tuple[AsyncEngine, AsyncEngine, Path, Path]]:
    a_dir, b_dir = tmp_path_factory.mktemp("seed-a"), tmp_path_factory.mktemp("seed-b")
    a = await _seeded(settings, "silkroad_seed_a", a_dir)
    b = await _seeded(settings, "silkroad_seed_b", b_dir)
    yield a, b, a_dir, b_dir
    await a.dispose()
    await b.dispose()


async def _dump(engine: AsyncEngine) -> dict[str, list[tuple[object, ...]]]:
    dump: dict[str, list[tuple[object, ...]]] = {}
    async with engine.connect() as conn:
        for table in [*DOMAIN, "product_tags", "promotion_products", "silkroad_snapshot"]:
            rows = await conn.execute(text(f"SELECT * FROM {table} ORDER BY 1, 2"))  # noqa: S608
            dump[table] = [tuple(row) for row in rows]
        groups = await conn.execute(
            text(
                "SELECT g.name, p.codename FROM faststudio_group g "
                "JOIN faststudio_group_permissions gp ON gp.group_id = g.id "
                "JOIN faststudio_permission p ON p.id = gp.permission_id ORDER BY 1, 2"
            )
        )
        dump["groups"] = [tuple(row) for row in groups]
    return dump


def _files(root: Path) -> dict[str, str]:
    return {
        str(path.relative_to(root)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


async def test_same_seed_same_data(seeded: tuple[AsyncEngine, AsyncEngine, Path, Path]) -> None:
    a, b, a_dir, b_dir = seeded
    dump_a, dump_b = await _dump(a), await _dump(b)
    for table in dump_a:
        assert dump_a[table] == dump_b[table], table
        assert dump_a[table], f"{table} is empty"
    assert _files(a_dir) == _files(b_dir)


async def test_data_is_consistent(seeded: tuple[AsyncEngine, AsyncEngine, Path, Path]) -> None:
    engine = seeded[0]
    session_maker = async_sessionmaker(engine)
    async with session_maker() as session:
        await _check(session, seeded[2])


async def _check(session: AsyncSession, uploads: Path) -> None:
    counts = {
        model.__tablename__: await session.scalar(select(func.count()).select_from(model))
        for model in (Seller, Customer, Order)
    }
    assert counts == {
        "sellers": SMALL.sellers,
        "customers": SMALL.customers,
        "orders": SMALL.orders,
    }
    totals = await session.execute(
        select(Order.total, func.sum(OrderItem.line_total))
        .join(OrderItem, OrderItem.order_id == Order.id)
        .group_by(Order.id)
    )
    assert all(total == lines for total, lines in totals)
    phones = (await session.scalars(select(Customer.phone))).all()
    assert all(phone.startswith("+998 00 ") for phone in phones)
    emails = (await session.scalars(select(Customer.email))).all()
    assert all(email.endswith("@example.com") for email in emails)
    seller_id = await session.scalar(select(auth.user.id).where(auth.user.username == "seller"))
    owned = await session.scalar(select(func.count()).where(Seller.owner_id == seller_id))
    assert owned == DEMO_SELLER_SHOPS
    mismatched = await session.scalar(
        text(
            "SELECT count(*) FROM products p WHERE p.units_sold <> coalesce("
            "(SELECT sum(quantity) FROM order_items i WHERE i.product_id = p.id), 0)"
        )
    )
    assert mismatched == 0
    images = await session.scalars(text("SELECT image FROM products"))
    assert all((uploads / key).is_file() for key in images)


async def test_seed_refuses_existing_data(
    seeded: tuple[AsyncEngine, AsyncEngine, Path, Path], tmp_path: Path
) -> None:
    with pytest.raises(RuntimeError, match="empty"):
        await seed(make_session_maker(seeded[0]), tmp_path, scale=SMALL)


#: Update together with SEED_VERSION. A different permission set changes the
#: template's rows and groups, so deployed templates must be rebuilt.
PERMISSIONS_FINGERPRINT = "097f9cebdd376663"


async def test_seed_version_follows_the_permissions(
    seeded: tuple[AsyncEngine, AsyncEngine, Path, Path],
) -> None:
    async with seeded[0].connect() as conn:
        codenames = sorted(
            (await conn.scalars(text("SELECT codename FROM faststudio_permission"))).all()
        )
    fingerprint = hashlib.sha256(f"{SEED_VERSION}:{','.join(codenames)}".encode()).hexdigest()[:16]
    assert fingerprint == PERMISSIONS_FINGERPRINT, (
        "The permissions changed: bump SEED_VERSION in silkroad/seed/__init__.py, "
        f"then set PERMISSIONS_FINGERPRINT = {fingerprint!r}"
    )
