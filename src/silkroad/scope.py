"""Row-level visibility (ADR-0014): a seller account sees only its own shops.

Accounts with ``sellers.see_all`` (the Admin, Operator and Viewer groups)
see everything. Everyone else sees the shops they own and the products,
images, order lines, orders, customers, addresses and reviews that belong
to those shops. FastStudio applies these rules to lists, counts, records,
choices, actions, exports, dashboards, uploads and the audit log.
"""

from __future__ import annotations

from faststudio import has_perm
from faststudio.auth.permissions import current_admin
from sqlalchemy import ColumnElement, Select, select
from starlette.requests import Request

from silkroad.models import (
    Address,
    Customer,
    Order,
    OrderItem,
    Product,
    ProductImage,
    Review,
    Seller,
)

SEE_ALL = "sellers.see_all"


async def sees_all(request: Request) -> bool:
    return await has_perm(request, SEE_ALL)


def _owner(request: Request) -> int:
    return int(current_admin(request).id)


def owned_sellers(request: Request) -> Select[int]:
    return select(Seller.id).where(Seller.owner_id == _owner(request))


def owned_products(request: Request) -> Select[int]:
    return select(Product.id).where(Product.seller_id.in_(owned_sellers(request)))


def scoped_orders(request: Request) -> Select[int]:
    return select(OrderItem.order_id).where(OrderItem.product_id.in_(owned_products(request)))


def scoped_customers(request: Request) -> Select[int]:
    return select(Order.customer_id).where(Order.id.in_(scoped_orders(request)))


async def seller_rows(request: Request) -> ColumnElement[bool] | None:
    return None if await sees_all(request) else Seller.owner_id == _owner(request)


async def product_rows(request: Request) -> ColumnElement[bool] | None:
    return None if await sees_all(request) else Product.seller_id.in_(owned_sellers(request))


async def product_image_rows(request: Request) -> ColumnElement[bool] | None:
    if await sees_all(request):
        return None
    return ProductImage.product_id.in_(owned_products(request))


async def order_item_rows(request: Request) -> ColumnElement[bool] | None:
    if await sees_all(request):
        return None
    return OrderItem.product_id.in_(owned_products(request))


async def order_rows(request: Request) -> ColumnElement[bool] | None:
    return None if await sees_all(request) else Order.id.in_(scoped_orders(request))


async def customer_rows(request: Request) -> ColumnElement[bool] | None:
    return None if await sees_all(request) else Customer.id.in_(scoped_customers(request))


async def address_rows(request: Request) -> ColumnElement[bool] | None:
    if await sees_all(request):
        return None
    return Address.customer_id.in_(scoped_customers(request))


async def review_rows(request: Request) -> ColumnElement[bool] | None:
    return None if await sees_all(request) else Review.product_id.in_(owned_products(request))
