"""Groups and demo accounts: who may do what (server-side, over HTTP)."""

from __future__ import annotations

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from silkroad.access import DOMAIN, group_codenames
from silkroad.db import auth
from tests.conftest import Client, demo_password
from tests.factories import Catalog, make_catalog


async def _login(client: Client, username: str) -> None:
    response = await client.login(username, demo_password(username))
    assert response.status_code == 200, response.text


async def _meta(client: Client) -> dict[str, dict[str, bool]]:
    models = (await client.get("/meta")).json()["models"]
    return {m["identity"]: m["permissions"] for m in models}


async def test_nobody_is_a_superuser(
    demo: dict[str, int], db: async_sessionmaker[AsyncSession]
) -> None:
    async with db() as session:
        users = (await session.scalars(select(auth.user))).all()
    assert {u.username for u in users} == {"admin", "seller", "viewer"}
    assert not any(u.is_superuser for u in users)


def test_unknown_codename_is_refused() -> None:
    with pytest.raises(LookupError):
        group_codenames("Viewer", {"products.view"})


async def test_admin_has_broad_rights_but_not_accounts(
    client: Client, demo: dict[str, int]
) -> None:
    await _login(client, "admin")
    meta = await _meta(client)
    for identity in DOMAIN:
        assert meta[identity] == {"view": True, "create": True, "edit": True, "delete": True}
    for identity in ("faststudio_user", "faststudio_group", "faststudio_permission"):
        assert meta[identity] == {"view": True, "create": False, "edit": False, "delete": False}
    assert meta["faststudio_audit_event"]["view"] is True


async def test_admin_cannot_change_a_demo_account(client: Client, demo: dict[str, int]) -> None:
    await _login(client, "admin")
    for username, user_id in demo.items():
        path = f"/models/faststudio_user/items/{user_id}"
        assert (await client.send("PATCH", path, {"is_active": False})).status_code == 403, username
        assert (await client.send("DELETE", path)).status_code == 403, username
        response = await client.send("PATCH", path, {"groups": []})
        assert response.status_code == 403, username


async def test_admin_cannot_grant_permissions(client: Client, demo: dict[str, int]) -> None:
    await _login(client, "admin")
    groups = (await client.get("/models/faststudio_group/items")).json()["items"]
    viewer = next(g for g in groups if g["data"]["name"] == "Viewer")
    response = await client.send(
        "PATCH", f"/models/faststudio_group/items/{viewer['pk']}", {"permissions": []}
    )
    assert response.status_code == 403


@pytest.mark.parametrize("identity", DOMAIN)
async def test_viewer_cannot_write(
    client: Client,
    demo: dict[str, int],
    db: async_sessionmaker[AsyncSession],
    identity: str,
) -> None:
    catalog: Catalog = await make_catalog(db)
    await _login(client, "viewer")
    meta = await _meta(client)
    assert meta[identity] == {"view": True, "create": False, "edit": False, "delete": False}
    assert (await client.send("POST", f"/models/{identity}/items", {})).status_code == 403
    if identity == "products":
        path = f"/models/products/items/{catalog.products[0]}"
        assert (await client.send("PATCH", path, {"stock": 1})).status_code == 403
        assert (await client.send("DELETE", path)).status_code == 403


async def test_viewer_and_seller_see_no_accounts_or_audit(
    client: Client, demo: dict[str, int]
) -> None:
    for username in ("viewer", "seller"):
        await _login(client, username)
        meta = await _meta(client)
        for identity in (
            "faststudio_user",
            "faststudio_group",
            "faststudio_permission",
            "faststudio_audit_event",
        ):
            assert identity not in meta, (username, identity)
        assert (await client.get("/models/faststudio_user/items")).status_code == 403
        await client.send("POST", "/auth/logout")


async def test_seller_may_edit_products_not_orders(client: Client, demo: dict[str, int]) -> None:
    await _login(client, "seller")
    meta = await _meta(client)
    assert meta["products"] == {"view": True, "create": True, "edit": True, "delete": False}
    assert meta["orders"] == {"view": True, "create": False, "edit": False, "delete": False}
    assert meta["regions"]["edit"] is False


async def test_demo_password_cannot_be_changed(client: Client, demo: dict[str, int]) -> None:
    for username in ("admin", "seller", "viewer"):
        await _login(client, username)
        body = {"current_password": demo_password(username), "new_password": "n" * 24}
        assert (await client.send("POST", "/auth/password", body)).status_code == 404
        assert (await client.send("POST", "/auth/sign-out-everywhere")).status_code == 404
        await client.send("POST", "/auth/logout")
