"""Model registrations: localized metadata, adapters, M2M and the composite key."""

from __future__ import annotations

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from tests.conftest import API, Client, create_user
from tests.factories import Catalog, make_catalog

DOMAIN_MODELS = {
    "regions",
    "cities",
    "sellers",
    "categories",
    "tags",
    "products",
    "product_images",
    "promotions",
    "customers",
    "addresses",
    "orders",
    "order_items",
    "reviews",
}


@pytest.fixture
async def root(client: Client, db: async_sessionmaker[AsyncSession]) -> Catalog:
    await create_user(db, "root", superuser=True)
    assert (await client.login("root")).status_code == 200
    return await make_catalog(db)


async def _meta(client: Client, locale: str = "en") -> dict[str, dict[str, object]]:
    response = await client.get("/meta", headers={"Accept-Language": locale})
    return {m["identity"]: m for m in response.json()["models"]}


async def test_every_domain_model_is_registered(client: Client, root: Catalog) -> None:
    assert set(await _meta(client)) >= DOMAIN_MODELS


@pytest.mark.parametrize(
    ("locale", "orders", "price"),
    [
        ("en", "Orders", "Price, UZS"),
        ("uz", "Buyurtmalar", "Narx, so'm"),
        ("ru", "Заказы", "Цена, сум"),
    ],
)
async def test_labels_are_localized(
    client: Client, root: Catalog, locale: str, orders: str, price: str
) -> None:
    meta = await _meta(client, locale)
    assert meta["orders"]["name_plural"] == orders
    fields = {f["name"]: f for f in meta["products"]["fields"]}  # type: ignore[attr-defined]
    assert fields["price"]["label"] == price


async def test_field_types(client: Client, root: Catalog) -> None:
    meta = await _meta(client)
    product = {f["name"]: f for f in meta["products"]["fields"]}  # type: ignore[attr-defined]
    order = {f["name"]: f for f in meta["orders"]["fields"]}  # type: ignore[attr-defined]
    review = {f["name"]: f for f in meta["reviews"]["fields"]}  # type: ignore[attr-defined]
    assert product["price"]["type"] == "decimal"
    assert product["color"]["type"] == "string"
    assert product["attributes"]["type"] == "json"
    assert order["ship_from"]["type"] == "time"
    assert review["rating"]["type"] == "enum"


async def _patch_product(client: Client, catalog: Catalog, body: dict[str, object]) -> int:
    response = await client.send("PATCH", f"/models/products/items/{catalog.products[0]}", body)
    return response.status_code


@pytest.mark.parametrize(
    "body",
    [
        {"price": "150000.50"},
        {"price": "-1"},
        {"color": "red"},
        {"color": "#12345"},
        {"attributes": {"nested": {"a": 1}}},
        {"attributes": [1, 2]},
        {"attributes": {f"k{i}": i for i in range(21)}},
        {"name": "x" * 161},
    ],
)
async def test_invalid_values_are_refused(
    client: Client, root: Catalog, body: dict[str, object]
) -> None:
    assert await _patch_product(client, root, body) == 422


async def test_database_checks_answer_conflict(client: Client, root: Catalog) -> None:
    assert await _patch_product(client, root, {"stock": -1}) == 409


async def test_valid_values_are_normalized(client: Client, root: Catalog) -> None:
    response = await client.send(
        "PATCH",
        f"/models/products/items/{root.products[0]}",
        {"price": "99000", "color": "#AABBCC", "attributes": {"material": "clay", "width_cm": 30}},
    )
    assert response.status_code == 200, response.text
    values = response.json()["data"]
    assert values["price"] == "99000"
    assert values["color"] == "#aabbcc"
    assert values["attributes"] == {"material": "clay", "width_cm": 30}


async def test_delivery_window_uses_time(client: Client, root: Catalog) -> None:
    response = await client.send(
        "PATCH",
        f"/models/orders/items/{root.orders[0]}",
        {"ship_from": "09:30", "ship_to": "18:00"},
    )
    assert response.status_code == 200, response.text
    assert response.json()["data"]["ship_from"].startswith("09:30")


async def test_rating_choices(client: Client, root: Catalog) -> None:
    base = {"title": "Lovely", "product_id": root.products[0], "customer_id": root.customer}
    bad = await client.send("POST", "/models/reviews/items", {**base, "rating": "6"})
    good = await client.send("POST", "/models/reviews/items", {**base, "rating": "5"})
    assert bad.status_code == 422
    assert good.status_code == 201, good.text


async def test_composite_key_order_item(client: Client, root: Catalog) -> None:
    body = {
        "order_id": root.orders[0],
        "product_id": root.products[0],
        "quantity": 2,
        "unit_price": "150000",
        "line_total": "300000",
    }
    created = await client.send("POST", "/models/order_items/items", body)
    assert created.status_code == 201, created.text
    key = f"{root.orders[0]},{root.products[0]}"
    assert (await client.get(f"/models/order_items/items/{key}")).status_code == 200
    duplicate = await client.send("POST", "/models/order_items/items", body)
    assert duplicate.status_code == 409


async def test_tags_are_many_to_many(client: Client, root: Catalog) -> None:
    tag = await client.send("POST", "/models/tags/items", {"name": "handmade"})
    assert tag.status_code == 201, tag.text
    tag_id = tag.json()["data"]["id"]
    response = await client.send(
        "PATCH", f"/models/products/items/{root.products[0]}", {"tags": [tag_id]}
    )
    assert response.status_code == 200, response.text
    assert response.json()["data"]["tags"] == [tag_id]


async def test_order_page_has_items_panel(client: Client, root: Catalog) -> None:
    meta = await _meta(client)
    related = meta["orders"]["related"]
    assert [r["name"] for r in related] == ["items"]  # type: ignore[attr-defined]


async def test_money_is_sent_as_plain_whole_som(
    client: Client, root: Catalog, db: async_sessionmaker[AsyncSession]
) -> None:
    # asyncpg decodes numeric(14, 0) 1950000 as Decimal('1.95E+6'); the UZS
    # adapter keeps scientific notation off the wire (proposed FastStudio issue).
    async with db() as session, session.begin():
        await session.execute(
            text(
                "INSERT INTO order_items (order_id, product_id, quantity, unit_price, "
                "line_total) VALUES (:o, :p, 1, 1950000, 1950000)"
            ),
            {"o": root.orders[0], "p": root.products[0]},
        )
        await session.execute(text("UPDATE orders SET total = 10000"))
    order = (await client.get(f"/models/orders/items/{root.orders[0]}")).json()
    assert order["data"]["total"] == 10000
    items = (await client.get("/models/order_items/items")).json()["items"]
    assert items
    assert {i["data"]["unit_price"] for i in items} == {"1950000"}
    assert {i["data"]["line_total"] for i in items} == {"1950000"}


@pytest.mark.parametrize("number", ["NaN", "Infinity", "-Infinity"])
async def test_attributes_refuse_non_finite_numbers(
    client: Client, root: Catalog, number: str
) -> None:
    # Python's JSON parser accepts these literals; PostgreSQL's JSONB does not.
    response = await client.http.patch(
        f"{API}/models/products/items/{root.products[0]}",
        content=f'{{"attributes": {{"weight": {number}}}}}',
        headers={**client.csrf(), "Content-Type": "application/json"},
    )
    assert response.status_code == 422, response.text


@pytest.mark.parametrize("number", [float("nan"), float("inf"), float("-inf")])
def test_attributes_adapter_refuses_non_finite_numbers(number: float) -> None:
    from silkroad.types import ATTRIBUTES_ADAPTER

    with pytest.raises(ValueError, match="finite"):
        ATTRIBUTES_ADAPTER.to_python({"weight": number})
