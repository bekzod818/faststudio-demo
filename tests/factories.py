"""Small helpers that insert a minimal catalog for HTTP tests."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from silkroad.models import (
    Category,
    City,
    Customer,
    Order,
    OrderStatus,
    Product,
    ProductStatus,
    Region,
    Seller,
)


@dataclass
class Catalog:
    region: int
    city: int
    category: int
    sellers: list[int]
    products: list[int]
    customer: int
    orders: list[int]


async def make_catalog(
    db: async_sessionmaker[AsyncSession], *, owners: tuple[int | None, ...] = (None, None)
) -> Catalog:
    """One region, city and category; one seller per owner with one product
    each; one customer with one paid order per product."""
    async with db() as session, session.begin():
        region = Region(name="Samarqand", code="SA")
        city = City(name="Samarqand", region=region)
        category = Category(name="Ceramics")
        session.add_all([region, city, category])
        await session.flush()
        sellers, products = [], []
        for index, owner in enumerate(owners):
            seller = Seller(
                name=f"Shop {index}", slug=f"shop-{index}", region_id=region.id, owner_id=owner
            )
            session.add(seller)
            await session.flush()
            product = Product(
                name=f"Bowl {index}",
                sku=f"SKU-{index}",
                seller_id=seller.id,
                category_id=category.id,
                status=ProductStatus.DRAFT,
                price=Decimal(150000),
                stock=5,
            )
            session.add(product)
            await session.flush()
            sellers.append(seller.id)
            products.append(product.id)
        customer = Customer(name="Test Customer", email="c@example.test", phone="+998 90 000 00 00")
        session.add(customer)
        await session.flush()
        orders = []
        for index, _ in enumerate(products):
            order = Order(
                number=f"SR-{index:06d}",
                customer_id=customer.id,
                status=OrderStatus.PAID,
                total=Decimal(150000),
            )
            session.add(order)
            await session.flush()
            orders.append(order.id)
        return Catalog(region.id, city.id, category.id, sellers, products, customer.id, orders)
