"""Row-level visibility: the seller account sees only its own shops' data."""

from __future__ import annotations

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from tests.conftest import Client, demo_password
from tests.factories import Catalog, make_catalog


@pytest.fixture
async def shops(demo: dict[str, int], db: async_sessionmaker[AsyncSession]) -> Catalog:
    """Shop 0 belongs to the seller account, shop 1 to nobody. Each order has
    one line of its shop's product."""
    from decimal import Decimal

    from silkroad.models import OrderItem, Review

    catalog = await make_catalog(db, owners=(demo["seller"], None))
    async with db() as session, session.begin():
        for order, product in zip(catalog.orders, catalog.products, strict=True):
            session.add(
                OrderItem(
                    order_id=order,
                    product_id=product,
                    quantity=1,
                    unit_price=Decimal(150000),
                    line_total=Decimal(150000),
                )
            )
            session.add(
                Review(title="Nice", product_id=product, customer_id=catalog.customer, rating=5)
            )
    return catalog


async def _login(client: Client, username: str) -> None:
    assert (await client.login(username, demo_password(username))).status_code == 200


async def _pks(client: Client, identity: str) -> list[str]:
    response = await client.get(f"/models/{identity}/items")
    assert response.status_code == 200, response.text
    return [row["pk"] for row in response.json()["items"]]


async def test_seller_lists_only_own_rows(client: Client, shops: Catalog) -> None:
    await _login(client, "seller")
    assert await _pks(client, "sellers") == [str(shops.sellers[0])]
    assert await _pks(client, "products") == [str(shops.products[0])]
    assert await _pks(client, "orders") == [str(shops.orders[0])]
    assert await _pks(client, "order_items") == [f"{shops.orders[0]},{shops.products[0]}"]
    assert len(await _pks(client, "reviews")) == 1
    assert await _pks(client, "customers") == [str(shops.customer)]


async def test_seller_cannot_open_or_change_other_shops(client: Client, shops: Catalog) -> None:
    await _login(client, "seller")
    other = f"/models/products/items/{shops.products[1]}"
    assert (await client.get(other)).status_code == 404
    assert (await client.send("PATCH", other, {"stock": 9})).status_code == 404
    assert (await client.get(f"/models/orders/items/{shops.orders[1]}")).status_code == 404


async def test_seller_cannot_move_a_product_to_another_shop(client: Client, shops: Catalog) -> None:
    await _login(client, "seller")
    path = f"/models/products/items/{shops.products[0]}"
    response = await client.send("PATCH", path, {"seller_id": shops.sellers[1]})
    assert response.status_code == 422


async def test_seller_cannot_create_for_another_shop(client: Client, shops: Catalog) -> None:
    await _login(client, "seller")
    body = {
        "name": "Plate",
        "sku": "SKU-NEW",
        "category_id": shops.category,
        "price": "50000",
        "stock": 3,
        "attributes": {},
    }
    other = await client.send(
        "POST", "/models/products/items", {**body, "seller_id": shops.sellers[1]}
    )
    own = await client.send(
        "POST", "/models/products/items", {**body, "seller_id": shops.sellers[0]}
    )
    assert other.status_code == 422
    assert own.status_code == 201, own.text


@pytest.mark.parametrize("username", ["seller", "admin"])
async def test_seller_owner_is_excluded(client: Client, shops: Catalog, username: str) -> None:
    # Nobody can see or reassign which account owns a shop (ModelAdmin.exclude).
    await _login(client, username)
    path = f"/models/sellers/items/{shops.sellers[0]}"
    assert "owner_id" not in (await client.get(path)).json()["data"]
    assert (await client.send("PATCH", path, {"owner_id": None})).status_code == 422
    assert (await client.send("PATCH", path, {"description": "Since 1890"})).status_code == 200


@pytest.mark.parametrize("username", ["admin", "viewer"])
async def test_see_all_accounts_see_every_shop(
    client: Client, shops: Catalog, username: str
) -> None:
    await _login(client, username)
    assert len(await _pks(client, "products")) == 2
    assert len(await _pks(client, "orders")) == 2


async def test_seller_choices_are_scoped(client: Client, shops: Catalog) -> None:
    await _login(client, "seller")
    response = await client.get("/models/products/fields/seller_id/choices")
    assert response.status_code == 200, response.text
    assert [c["value"] for c in response.json()["items"]] == [str(shops.sellers[0])]
