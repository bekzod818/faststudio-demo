"""List filters (FastStudio 1.1, ADR-0032) and localized enum labels (ADR-0033)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from silkroad.models import Order
from tests.conftest import Client, demo_password
from tests.factories import Catalog, make_catalog

FILTERS = {
    "products": {
        "status": "choice",
        "seller_id": "relation",
        "category_id": "relation",
        "stock": "number_range",
        "created_at": "datetime_range",
    },
    "orders": {
        "status": "choice",
        "customer_id": "relation",
        "total": "number_range",
        "created_at": "datetime_range",
    },
    "reviews": {"rating": "choice", "product_id": "relation", "created_at": "datetime_range"},
    "sellers": {"verified": "boolean", "region_id": "relation"},
    "promotions": {"active": "boolean", "valid_from": "date_range"},
    "customers": {"city_id": "relation", "created_at": "datetime_range"},
}


@pytest.fixture
async def shops(demo: dict[str, int], db: async_sessionmaker[AsyncSession]) -> Catalog:
    """Shop 0 belongs to the seller account, shop 1 to nobody."""
    return await make_catalog(db, owners=(demo["seller"], None))


async def _login(client: Client, username: str) -> None:
    assert (await client.login(username, demo_password(username))).status_code == 200


async def _models(client: Client, locale: str = "en") -> dict[str, dict[str, object]]:
    response = await client.get("/meta", headers={"Accept-Language": locale})
    return {m["identity"]: m for m in response.json()["models"]}


async def _pks(client: Client, identity: str, params: dict[str, str]) -> list[str]:
    response = await client.get(f"/models/{identity}/items", params=params)
    assert response.status_code == 200, response.text
    return [row["pk"] for row in response.json()["items"]]


@pytest.mark.usefixtures("shops")
async def test_filters_in_meta(client: Client) -> None:
    await _login(client, "admin")
    models = await _models(client)
    for identity, expected in FILTERS.items():
        filters = models[identity]["list_filter"]
        assert {f["field"]: f["kind"] for f in filters} == expected  # type: ignore[attr-defined]


async def test_relation_filter(client: Client, shops: Catalog) -> None:
    await _login(client, "admin")
    params = {"filter[seller_id]": str(shops.sellers[1])}
    assert await _pks(client, "products", params) == [str(shops.products[1])]


async def test_seller_picker_and_filter_keep_the_row_scope(client: Client, shops: Catalog) -> None:
    await _login(client, "seller")
    picker = await client.get("/models/products/fields/seller_id/choices")
    assert picker.status_code == 200
    assert [c["value"] for c in picker.json()["items"]] == [str(shops.sellers[0])]
    other = str(shops.sellers[1])
    one = await client.get("/models/products/fields/seller_id/choices", params={"value": other})
    assert one.status_code == 404
    assert await _pks(client, "products", {"filter[seller_id]": other}) == []


async def test_number_and_datetime_ranges(
    client: Client, shops: Catalog, db: async_sessionmaker[AsyncSession]
) -> None:
    old = datetime(2026, 1, 15, 12, tzinfo=UTC)
    async with db() as session, session.begin():
        await session.execute(
            update(Order).where(Order.id == shops.orders[0]).values(created_at=old)
        )
        await session.execute(update(Order).where(Order.id == shops.orders[1]).values(total=900))
    await _login(client, "admin")
    january = {
        "filter[created_at][gte]": (old - timedelta(days=1)).isoformat(),
        "filter[created_at][lte]": (old + timedelta(days=1)).isoformat(),
    }
    assert await _pks(client, "orders", january) == [str(shops.orders[0])]
    assert await _pks(client, "orders", {"filter[total][lte]": "1000"}) == [str(shops.orders[1])]
    bad = await client.get("/models/orders/items", params={"filter[total][lte]": "1e3"})
    assert bad.status_code == 400


@pytest.mark.parametrize(
    ("locale", "draft", "shipped"),
    [
        ("en", "Draft", "Shipped"),
        ("uz", "Qoralama", "Jo'natilgan"),
        ("ru", "Черновик", "Отправлен"),
    ],
)
@pytest.mark.usefixtures("shops")
async def test_status_labels_are_localized(
    client: Client, locale: str, draft: str, shipped: str
) -> None:
    await _login(client, "admin")
    models = await _models(client, locale)

    def labels(identity: str) -> dict[str, str]:
        fields = {f["name"]: f for f in models[identity]["fields"]}  # type: ignore[attr-defined]
        return {c["value"]: c["label"] for c in fields["status"]["choices"]}

    assert labels("products")["DRAFT"] == draft
    assert labels("orders")["SHIPPED"] == shipped
