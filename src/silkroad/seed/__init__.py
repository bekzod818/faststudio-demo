"""Deterministic demo data: the same seed always writes the same rows and images.

Dates are relative to the fixed ``ANCHOR``; the reset shifts them to "now"
(docs/reset.md). Run on an empty, migrated database::

    python -m silkroad.seed --uploads /data/seed-uploads
"""

from __future__ import annotations

import asyncio
import bisect
import random
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx
from fastapi import FastAPI
from faststudio.storage import LocalStorage
from sqlalchemy import func, insert, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from silkroad.access import bootstrap_access
from silkroad.db import auth
from silkroad.models import (
    Address,
    Category,
    City,
    Customer,
    Order,
    OrderItem,
    OrderStatus,
    Product,
    ProductImage,
    ProductStatus,
    Promotion,
    Region,
    Review,
    Seller,
    Snapshot,
    Tag,
    product_tags,
    promotion_products,
)
from silkroad.seed import data, images

SEED = 20261225
#: Bump whenever the generated data changes without a migration, so deployed
#: templates are rebuilt (`reset init --if-missing` compares it). New
#: permissions count: an added action or ``extra_permissions`` key changes
#: the permission rows and the groups built from them.
SEED_VERSION = 3
#: Seeded dates are relative to this instant; the reset moves them to now.
ANCHOR = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
#: How many shops the "seller" demo account owns.
DEMO_SELLER_SHOPS = 3
CHUNK = 5000
Row = dict[str, Any]


@dataclass(frozen=True)
class Scale:
    sellers: int = 50
    products: int = 2000
    customers: int = 5000
    orders: int = 20000
    reviews: int = 8000
    gallery_products: int = 300


FULL = Scale()
SMALL = Scale(sellers=6, products=60, customers=80, orders=300, reviews=100, gallery_products=10)


async def sync_permissions(app: FastAPI) -> None:
    """Let FastStudio create the permission rows (it does so on the first request)."""
    transport = httpx.ASGITransport(app=app)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=transport, base_url="https://seed.invalid") as client,
    ):
        await client.get("/admin/api/v1/auth/me")


class _Seeder:
    def __init__(
        self, session: AsyncSession, storage: LocalStorage, scale: Scale, owner: int
    ) -> None:
        self.session = session
        self.storage = storage
        self.scale = scale
        self.owner = owner
        self.rng = random.Random(SEED)

    # ------------------------------------------------------------- helpers

    async def _insert(self, target: Any, rows: Sequence[dict[str, Any]]) -> None:
        for start in range(0, len(rows), CHUNK):
            await self.session.execute(insert(target), list(rows[start : start + CHUNK]))

    async def _file(self, name: str, content: bytes) -> str:
        key = f"{self.rng.getrandbits(128):032x}/{name}"

        async def chunks() -> AsyncIterator[bytes]:
            yield content

        await self.storage.save(key, chunks())
        return key

    def _ago(self, low_days: float, high_days: float) -> datetime:
        seconds = self.rng.uniform(low_days, high_days) * 86400
        return (ANCHOR - timedelta(seconds=seconds)).replace(microsecond=0)

    def _person(self) -> tuple[str, str]:
        female = self.rng.random() < 0.5
        first = self.rng.choice(data.FEMALE_NAMES if female else data.MALE_NAMES)
        last = self.rng.choice(data.SURNAMES) + ("a" if female else "")
        return first, last

    def _phone(self) -> str:
        r = self.rng
        return f"+998 00 {r.randint(100, 999)} {r.randint(10, 99)} {r.randint(10, 99)}"

    # ---------------------------------------------------------------- data

    async def run(self) -> None:
        await self.places()
        await self.categories()
        await self.tags()
        await self.sellers()
        await self.products()
        await self.customers()
        await self.orders()
        await self.reviews()
        await self.promotions()
        self.session.add(Snapshot(id=1, anchor_at=ANCHOR))
        await self.session.flush()

    async def places(self) -> None:
        regions: list[Row] = []
        cities: list[Row] = []
        for region_id, (name, code, names) in enumerate(data.REGIONS, start=1):
            regions.append({"id": region_id, "name": name, "code": code})
            for city in names:
                cities.append({"id": len(cities) + 1, "name": city, "region_id": region_id})
        await self._insert(Region, regions)
        await self._insert(City, cities)
        self.region_ids = [r["id"] for r in regions]
        self.city_ids = [c["id"] for c in cities]
        self.city_region = {c["id"]: c["region_id"] for c in cities}

    async def categories(self) -> None:
        rows: list[dict[str, Any]] = []
        self.subcategories: list[tuple[int, str, str]] = []  # (id, name, craft)
        for craft, _children in data.CATEGORIES:
            rows.append({"id": len(rows) + 1, "name": craft, "parent_id": None})
        for parent_id, (craft, children) in enumerate(data.CATEGORIES, start=1):
            for child in children:
                child_id = len(rows) + 1
                rows.append({"id": child_id, "name": child, "parent_id": parent_id})
                self.subcategories.append((child_id, child, craft))
        for row in rows:
            row["description"] = ""
        await self._insert(Category, rows)

    async def tags(self) -> None:
        rows = [{"id": i, "name": name} for i, name in enumerate(data.TAGS, start=1)]
        await self._insert(Tag, rows)
        self.tag_ids = [r["id"] for r in rows]

    async def sellers(self) -> None:
        rows: list[Row] = []
        names: set[str] = set()
        for seller_id in range(1, self.scale.sellers + 1):
            while True:
                word = self.rng.choice(data.CRAFT_WORDS)
                name = f"{word} {self.rng.choice(data.SHOP_SUFFIXES)}"
                if name not in names:
                    names.add(name)
                    break
            slug = f"{name.lower().replace(' ', '-').replace("'", '')}-{seller_id}"
            rows.append(
                {
                    "id": seller_id,
                    "name": name,
                    "slug": slug,
                    "region_id": self.rng.choice(self.region_ids),
                    "owner_id": self.owner if seller_id <= DEMO_SELLER_SHOPS else None,
                    "verified": self.rng.random() < 0.7,
                    "logo": await self._file(f"logo-{seller_id}.png", images.logo(self.rng)),
                    "description": f"Family workshop since {self.rng.randint(1950, 2020)}.",
                    "created_at": self._ago(400, 900),
                }
            )
        await self._insert(Seller, rows)
        self.seller_ids = [r["id"] for r in rows]

    async def products(self) -> None:
        rows: list[Row] = []
        tag_links: list[Row] = []
        self.published: list[tuple[int, Decimal]] = []
        statuses = (ProductStatus.PUBLISHED, ProductStatus.DRAFT, ProductStatus.ARCHIVED)
        for product_id in range(1, self.scale.products + 1):
            category_id, subcategory, craft = self.rng.choice(self.subcategories)
            low, high = data.PRICE_RANGES[craft]
            price = Decimal(self.rng.randint(low // 1000, high // 1000) * 1000)
            status = self.rng.choices(statuses, weights=(80, 15, 5))[0]
            created = self._ago(30, 500)
            stock = self.rng.randint(1, 60) if status is ProductStatus.PUBLISHED else 0
            noun = self.rng.choice(data.PRODUCT_NOUNS[subcategory])
            rows.append(
                {
                    "id": product_id,
                    "name": f"{self.rng.choice(data.ADJECTIVES)} {noun}",
                    "sku": f"SR-{product_id:05d}",
                    "seller_id": self.rng.choice(self.seller_ids),
                    "category_id": category_id,
                    "status": status,
                    "price": price,
                    "stock": stock,
                    "attributes": {
                        "craft": craft.lower(),
                        "handmade": "yes",
                        "weight_g": self.rng.randint(50, 4000),
                    },
                    "image": await self._file(
                        f"product-{product_id}.png", images.draw(craft, self.rng)
                    ),
                    "color": f"#{self.rng.getrandbits(24):06x}",
                    "description": f"{craft} from the Silk Road, made by hand.",
                    "published_at": created + timedelta(days=1)
                    if status is ProductStatus.PUBLISHED
                    else None,
                    "created_at": created,
                }
            )
            for tag_id in self.rng.sample(self.tag_ids, self.rng.randint(1, 3)):
                tag_links.append({"product_id": product_id, "tag_id": tag_id})
            if status is ProductStatus.PUBLISHED:
                self.published.append((product_id, price))
        await self._insert(Product, rows)
        await self._insert(product_tags, tag_links)
        self.product_ids = [r["id"] for r in rows]
        crafts = {r["id"]: str(r["attributes"]["craft"]) for r in rows}
        gallery: list[Row] = []
        for product_id in self.rng.sample(self.product_ids, self.scale.gallery_products):
            craft = next(c for c, _ in data.CATEGORIES if c.lower() == crafts[product_id])
            for position in range(self.rng.randint(1, 3)):
                gallery.append(
                    {
                        "id": len(gallery) + 1,
                        "caption": f"View {position + 1}",
                        "product_id": product_id,
                        "image": await self._file(
                            f"product-{product_id}-{position + 1}.png",
                            images.draw(craft, self.rng),
                        ),
                        "position": position,
                    }
                )
        await self._insert(ProductImage, gallery)

    async def customers(self) -> None:
        customers: list[Row] = []
        addresses: list[Row] = []
        for customer_id in range(1, self.scale.customers + 1):
            first, last = self._person()
            local = f"{first}.{last}".lower().replace("'", "")
            city_id = self.rng.choice(self.city_ids)
            # Growth: more recent sign-ups (a square root skews toward "now").
            days = 540 * (1 - self.rng.random() ** 0.6)
            customers.append(
                {
                    "id": customer_id,
                    "name": f"{first} {last}",
                    "email": f"{local}{customer_id}@example.com",
                    "phone": self._phone(),
                    "city_id": city_id,
                    "created_at": self._ago(days, days),
                }
            )
            for _ in range(self.rng.choice((1, 1, 2))):
                addresses.append(
                    {
                        "id": len(addresses) + 1,
                        "street": f"{self.rng.choice(data.STREETS)} ko'chasi, "
                        f"{self.rng.randint(1, 140)}-uy",
                        "customer_id": customer_id,
                        "city_id": city_id,
                        "postal_code": f"{self.rng.randint(100000, 230999)}",
                    }
                )
        await self._insert(Customer, customers)
        await self._insert(Address, addresses)
        self.customer_created = {c["id"]: c["created_at"] for c in customers}
        self.customer_address: dict[int, int] = {}
        for address in addresses:
            self.customer_address.setdefault(address["customer_id"], address["id"])

    def _order_time(self) -> datetime:
        """A moment in one of the twelve calendar months before ANCHOR's month,
        weighted by season."""
        months = []
        for back in range(1, 13):
            index = ANCHOR.year * 12 + ANCHOR.month - 1 - back
            first = datetime(index // 12, index % 12 + 1, 1, tzinfo=UTC)
            months.append(first)
        first = self.rng.choices(months, weights=[data.MONTH_WEIGHTS[m.month] for m in months])[0]
        following = datetime(first.year + first.month // 12, first.month % 12 + 1, 1, tzinfo=UTC)
        seconds = self.rng.uniform(0, (following - first).total_seconds())
        return (first + timedelta(seconds=seconds)).replace(microsecond=0)

    def _status(self, age: timedelta) -> OrderStatus:
        s = OrderStatus
        options: tuple[tuple[OrderStatus, int], ...]
        if age > timedelta(days=14):
            options = ((s.DELIVERED, 88), (s.CANCELLED, 7), (s.SHIPPED, 5))
        elif age > timedelta(days=3):
            options = ((s.SHIPPED, 50), (s.PAID, 30), (s.DELIVERED, 15), (s.CANCELLED, 5))
        else:
            options = ((s.NEW, 40), (s.PAID, 45), (s.SHIPPED, 15))
        return self.rng.choices([o for o, _ in options], weights=[w for _, w in options])[0]

    async def orders(self) -> None:
        orders: list[Row] = []
        items: list[Row] = []
        # Customers by sign-up time: an order goes to someone who had signed up.
        by_signup = sorted(self.customer_created, key=lambda c: (self.customer_created[c], c))
        signups = [self.customer_created[c] for c in by_signup]
        for order_id in range(1, self.scale.orders + 1):
            created = self._order_time()
            known = max(1, bisect.bisect_right(signups, created))
            customer_id = by_signup[self.rng.randrange(known)]
            created = max(created, self.customer_created[customer_id])
            lines = self.rng.sample(self.published, self.rng.choice((1, 1, 1, 2, 2, 3, 4)))
            total = Decimal(0)
            for product_id, price in lines:
                quantity = self.rng.choice((1, 1, 1, 2, 3))
                items.append(
                    {
                        "order_id": order_id,
                        "product_id": product_id,
                        "quantity": quantity,
                        "unit_price": price,
                        "line_total": price * quantity,
                    }
                )
                total += price * quantity
            window = self.rng.random() < 0.7
            start = self.rng.randint(9, 17)
            orders.append(
                {
                    "id": order_id,
                    "number": f"SR-{order_id:06d}",
                    "customer_id": customer_id,
                    "address_id": self.customer_address.get(customer_id),
                    "status": self._status(ANCHOR - created),
                    "created_at": created,
                    "ship_from": time(start) if window else None,
                    "ship_to": time(min(start + self.rng.randint(2, 4), 21)) if window else None,
                    "total": int(total),
                    "note": "",
                }
            )
        await self._insert(Order, orders)
        await self._insert(OrderItem, items)
        await self.session.execute(
            text(
                "UPDATE products SET units_sold = s.units FROM (SELECT product_id, "
                "sum(quantity) AS units FROM order_items GROUP BY product_id) AS s "
                "WHERE products.id = s.product_id"
            )
        )

    async def reviews(self) -> None:
        rows: list[Row] = []
        customer_ids = list(self.customer_created)
        for review_id in range(1, self.scale.reviews + 1):
            title, rating = self.rng.choice(data.REVIEW_TITLES)
            rows.append(
                {
                    "id": review_id,
                    "title": title,
                    "product_id": self.rng.choice(self.published)[0],
                    "customer_id": self.rng.choice(customer_ids),
                    "rating": rating,
                    "text": self.rng.choice(data.REVIEW_TEXTS),
                    "created_at": self._ago(0, 365),
                }
            )
        await self._insert(Review, rows)

    async def promotions(self) -> None:
        rows: list[Row] = []
        links: list[Row] = []
        for promotion_id, (code, name, percent) in enumerate(data.PROMOTIONS, start=1):
            start = (ANCHOR - timedelta(days=self.rng.randint(-20, 300))).date()
            rows.append(
                {
                    "id": promotion_id,
                    "code": code,
                    "name": name,
                    "discount_percent": percent,
                    "valid_from": start,
                    "valid_to": start + timedelta(days=self.rng.randint(7, 45)),
                    "active": self.rng.random() < 0.6,
                }
            )
            count = min(len(self.product_ids), self.rng.randint(5, 30))
            for product_id in sorted(self.rng.sample(self.product_ids, count)):
                links.append({"promotion_id": promotion_id, "product_id": product_id})
        await self._insert(Promotion, rows)
        await self._insert(promotion_products, links)


SERIAL_TABLES = (
    "regions",
    "cities",
    "categories",
    "tags",
    "sellers",
    "products",
    "product_images",
    "customers",
    "addresses",
    "orders",
    "reviews",
    "promotions",
)


async def seed(
    session_maker: async_sessionmaker[AsyncSession],
    uploads: Path,
    *,
    scale: Scale = FULL,
) -> None:
    """Fill an empty, migrated database whose permission rows already exist."""
    async with session_maker() as session:
        if await session.scalar(select(func.count()).select_from(auth.user)):
            raise RuntimeError("the database already has users: seed only an empty database")
    users = await bootstrap_access(session_maker)
    await asyncio.to_thread(uploads.mkdir, parents=True, exist_ok=True)
    storage = LocalStorage(uploads)
    async with session_maker() as session, session.begin():
        await _Seeder(session, storage, scale, owner=users["seller"]).run()
        for table in SERIAL_TABLES:
            await session.execute(
                text(
                    f"SELECT setval(pg_get_serial_sequence('{table}', 'id'), "  # noqa: S608
                    f"(SELECT coalesce(max(id), 1) FROM {table}))"
                )
            )
