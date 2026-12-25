"""Users, groups and permissions cannot be changed by anyone, superusers included."""

from __future__ import annotations

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from silkroad.db import auth
from tests.conftest import Client, create_user

ACCOUNT_MODELS = ("faststudio_user", "faststudio_group", "faststudio_permission")


async def _signed_in_root(client: Client, db: async_sessionmaker[AsyncSession]) -> int:
    await create_user(db, "root", superuser=True)
    other = await create_user(db, "admin")
    assert (await client.login("root")).status_code == 200
    return other


async def _group(db: async_sessionmaker[AsyncSession]) -> int:
    async with db() as session, session.begin():
        group = auth.group(name="Viewer")
        session.add(group)
        await session.flush()
        return int(group.id)


@pytest.mark.parametrize("identity", ACCOUNT_MODELS)
async def test_meta_offers_view_only(
    client: Client, db: async_sessionmaker[AsyncSession], identity: str
) -> None:
    await _signed_in_root(client, db)
    models = {m["identity"]: m for m in (await client.get("/meta")).json()["models"]}
    assert models[identity]["permissions"] == {
        "view": True,
        "create": False,
        "edit": False,
        "delete": False,
    }


async def test_user_cannot_be_created(client: Client, db: async_sessionmaker[AsyncSession]) -> None:
    await _signed_in_root(client, db)
    response = await client.send(
        "POST", "/models/faststudio_user/items", {"username": "mallory", "is_superuser": True}
    )
    assert response.status_code == 403


@pytest.mark.parametrize(
    "body", [{"is_active": False}, {"is_superuser": True}, {"email": "x@example.test"}]
)
async def test_demo_user_cannot_be_edited(
    client: Client, db: async_sessionmaker[AsyncSession], body: dict[str, object]
) -> None:
    other = await _signed_in_root(client, db)
    response = await client.send("PATCH", f"/models/faststudio_user/items/{other}", body)
    assert response.status_code == 403


async def test_demo_user_cannot_be_deleted(
    client: Client, db: async_sessionmaker[AsyncSession]
) -> None:
    other = await _signed_in_root(client, db)
    response = await client.send("DELETE", f"/models/faststudio_user/items/{other}")
    assert response.status_code == 403


async def test_password_cannot_be_set(client: Client, db: async_sessionmaker[AsyncSession]) -> None:
    other = await _signed_in_root(client, db)
    response = await client.send(
        "POST", f"/models/faststudio_user/items/{other}/password", {"new_password": "n" * 24}
    )
    assert response.status_code == 404  # no account manager: the route does not exist


async def test_group_cannot_be_changed(
    client: Client, db: async_sessionmaker[AsyncSession]
) -> None:
    await _signed_in_root(client, db)
    group = await _group(db)
    assert (
        await client.send("POST", "/models/faststudio_group/items", {"name": "Root"})
    ).status_code == 403
    assert (
        await client.send("PATCH", f"/models/faststudio_group/items/{group}", {"name": "X"})
    ).status_code == 403
    assert (
        await client.send("DELETE", f"/models/faststudio_group/items/{group}")
    ).status_code == 403
