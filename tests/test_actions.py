"""Actions: ship, publish/unpublish, discounts and delete_selected."""

from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from silkroad.models import Order, OrderStatus, Product, ProductStatus
from tests.conftest import Client, demo_password
from tests.factories import make_catalog


async def _login(client: Client, username: str) -> None:
    assert (await client.login(username, demo_password(username))).status_code == 200


async def _run(client: Client, identity: str, name: str, pks: Sequence[object]) -> tuple[int, str]:
    response = await client.send(
        "POST", f"/models/{identity}/actions/{name}", {"pks": [str(pk) for pk in pks]}
    )
    body = response.json()
    message = body.get("message") or body.get("error", {}).get("message", "")
    return response.status_code, message


async def test_ship_paid_orders(
    client: Client, demo: dict[str, int], db: async_sessionmaker[AsyncSession]
) -> None:
    catalog = await make_catalog(db)
    await _login(client, "admin")
    status, message = await _run(client, "orders", "mark_shipped", catalog.orders)
    assert status == 200, message
    async with db() as session:
        statuses = set(await session.scalars(select(Order.status)))
    assert statuses == {OrderStatus.SHIPPED}


async def test_ship_refuses_unpaid_orders_in_russian(
    client: Client, demo: dict[str, int], db: async_sessionmaker[AsyncSession]
) -> None:
    catalog = await make_catalog(db)
    async with db() as session, session.begin():
        order = await session.get(Order, catalog.orders[0])
        assert order is not None
        order.status = OrderStatus.NEW
    await _login(client, "admin")
    response = await client.http.post(
        "/admin/api/v1/models/orders/actions/mark_shipped",
        json={"pks": [str(pk) for pk in catalog.orders]},
        headers={**client.csrf(), "Accept-Language": "ru"},
    )
    assert response.status_code == 409
    assert "Отправить можно только оплаченные" in response.json()["error"]["message"]
    async with db() as session:  # all or nothing
        assert set(await session.scalars(select(Order.status))) == {
            OrderStatus.NEW,
            OrderStatus.PAID,
        }


async def test_viewer_and_seller_cannot_ship(
    client: Client, demo: dict[str, int], db: async_sessionmaker[AsyncSession]
) -> None:
    catalog = await make_catalog(db, owners=(demo["seller"], None))
    for username in ("viewer", "seller"):
        await _login(client, username)
        status, _ = await _run(client, "orders", "mark_shipped", catalog.orders[:1])
        assert status == 403, username
        await client.send("POST", "/auth/logout")


async def test_publish_and_unpublish(
    client: Client, demo: dict[str, int], db: async_sessionmaker[AsyncSession]
) -> None:
    catalog = await make_catalog(db, owners=(demo["seller"], None))
    await _login(client, "seller")
    status, message = await _run(client, "products", "publish", catalog.products[:1])
    assert status == 200, message
    async with db() as session:
        product = await session.get(Product, catalog.products[0])
        assert product is not None
        assert product.status is ProductStatus.PUBLISHED
        assert product.published_at is not None
    status, _ = await _run(client, "products", "unpublish", catalog.products[:1])
    assert status == 200
    status, _ = await _run(client, "products", "publish", catalog.products[1:])
    assert status == 404  # another shop's product is invisible to the seller


async def test_publish_refuses_empty_stock(
    client: Client, demo: dict[str, int], db: async_sessionmaker[AsyncSession]
) -> None:
    catalog = await make_catalog(db)
    async with db() as session, session.begin():
        product = await session.get(Product, catalog.products[0])
        assert product is not None
        product.stock = 0
    await _login(client, "admin")
    status, message = await _run(client, "products", "publish", catalog.products)
    assert status == 409
    assert "SKU-0" in message


async def test_discounts(
    client: Client, demo: dict[str, int], db: async_sessionmaker[AsyncSession]
) -> None:
    catalog = await make_catalog(db)
    await _login(client, "admin")
    assert (await _run(client, "products", "discount_10", catalog.products[:1]))[0] == 200
    assert (await _run(client, "products", "discount_20", catalog.products[:1]))[0] == 200
    async with db() as session:
        product = await session.get(Product, catalog.products[0])
        assert product is not None
        assert product.price == Decimal(108000)  # 150000 * 0.9 * 0.8


async def test_discount_keeps_a_minimum_price(
    client: Client, demo: dict[str, int], db: async_sessionmaker[AsyncSession]
) -> None:
    catalog = await make_catalog(db)
    async with db() as session, session.begin():
        product = await session.get(Product, catalog.products[0])
        assert product is not None
        product.price = Decimal(1100)
    await _login(client, "admin")
    assert (await _run(client, "products", "discount_20", catalog.products[:1]))[0] == 409


async def test_delete_selected_only_where_safe(client: Client, demo: dict[str, int]) -> None:
    await _login(client, "admin")
    meta = {m["identity"]: m for m in (await client.get("/meta")).json()["models"]}
    with_delete = {
        identity
        for identity, model in meta.items()
        if any(a["name"] == "delete_selected" for a in model.get("actions", []))
    }
    assert with_delete == {"tags", "promotions", "reviews"}


async def test_status_changes_only_through_actions(
    client: Client, demo: dict[str, int], db: async_sessionmaker[AsyncSession]
) -> None:
    catalog = await make_catalog(db, owners=(demo["seller"], None))
    async with db() as session, session.begin():
        product = await session.get(Product, catalog.products[0])
        assert product is not None
        product.stock = 0
    await _login(client, "seller")
    path = f"/models/products/items/{catalog.products[0]}"
    assert (await client.send("PATCH", path, {"status": "PUBLISHED"})).status_code == 422
    assert (await _run(client, "products", "publish", catalog.products[:1]))[0] == 409


async def test_only_the_marketplace_verifies_shops(
    client: Client, demo: dict[str, int], db: async_sessionmaker[AsyncSession]
) -> None:
    catalog = await make_catalog(db, owners=(demo["seller"], None))
    own = catalog.sellers[0]
    await _login(client, "seller")
    path = f"/models/sellers/items/{own}"
    assert (await client.send("PATCH", path, {"verified": True})).status_code == 422
    assert (await _run(client, "sellers", "verify", [own]))[0] == 403
    await client.send("POST", "/auth/logout")
    await _login(client, "admin")
    assert (await _run(client, "sellers", "verify", [own]))[0] == 200
    assert (await client.get(path)).json()["data"]["verified"] is True
    assert (await _run(client, "sellers", "unverify", [own]))[0] == 200
    assert (await client.get(path)).json()["data"]["verified"] is False
