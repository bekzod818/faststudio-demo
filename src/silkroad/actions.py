"""Bulk and row actions (ADR-0015). Actions change rows; FastStudio commits."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal

from faststudio.actions import ActionRefused, action
from faststudio.i18n import request_locale
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.requests import Request

from silkroad.i18n import t
from silkroad.models import Order, OrderStatus, Product, ProductStatus, Seller

#: A discount never takes a price below this many som.
MIN_PRICE = Decimal(1000)


def _say(request: Request, text: dict[str, str], **values: object) -> str:
    return text.get(request_locale(request), text["en"]).format(**values)


@action(
    label=t("Mark as shipped", "Jo'natildi deb belgilash", "Отметить как отправленные"),
    permission="ship",
    confirm=t(
        "Mark the selected paid orders as shipped?",
        "Tanlangan to'langan buyurtmalar jo'natildi deb belgilansinmi?",
        "Отметить выбранные оплаченные заказы как отправленные?",
    ),
    placement="both",
)
async def mark_shipped(request: Request, _session: AsyncSession, orders: Sequence[Order]) -> str:
    unpaid = [order.number for order in orders if order.status is not OrderStatus.PAID]
    if unpaid:
        raise ActionRefused(
            _say(
                request,
                t(
                    "Only paid orders can be shipped: {numbers}.",
                    "Faqat to'langan buyurtmalarni jo'natish mumkin: {numbers}.",
                    "Отправить можно только оплаченные заказы: {numbers}.",
                ),
                numbers=", ".join(unpaid[:5]),
            )
        )
    for order in orders:
        order.status = OrderStatus.SHIPPED
    return _say(
        request,
        t("{n} order(s) shipped.", "{n} ta buyurtma jo'natildi.", "Отправлено заказов: {n}."),
        n=len(orders),
    )


@action(
    label=t("Publish", "Nashr qilish", "Опубликовать"),
    permission="publish",
    placement="both",
)
async def publish(request: Request, _session: AsyncSession, products: Sequence[Product]) -> str:
    empty = [product.sku for product in products if product.stock <= 0]
    if empty:
        raise ActionRefused(
            _say(
                request,
                t(
                    "Products out of stock cannot be published: {skus}.",
                    "Qoldig'i yo'q mahsulotlarni nashr qilib bo'lmaydi: {skus}.",
                    "Нельзя опубликовать товары без остатка: {skus}.",
                ),
                skus=", ".join(empty[:5]),
            )
        )
    now = datetime.now(UTC)
    for product in products:
        if product.status is not ProductStatus.PUBLISHED:
            product.status = ProductStatus.PUBLISHED
            product.published_at = now
    return _say(
        request,
        t("{n} product(s) published.", "{n} ta mahsulot nashr qilindi.", "Опубликовано: {n}."),
        n=len(products),
    )


@action(
    label=t("Unpublish", "Nashrdan olish", "Снять с публикации"),
    permission="publish",
    placement="both",
)
async def unpublish(request: Request, _session: AsyncSession, products: Sequence[Product]) -> str:
    for product in products:
        product.status = ProductStatus.DRAFT
        product.published_at = None
    return _say(
        request,
        t(
            "{n} product(s) moved to drafts.",
            "{n} ta mahsulot qoralamaga o'tkazildi.",
            "В черновики перенесено: {n}.",
        ),
        n=len(products),
    )


def _discount(percent: int) -> object:
    factor = (Decimal(100) - percent) / 100

    async def apply(request: Request, _session: AsyncSession, products: Sequence[Product]) -> str:
        new_prices = {
            product.id: (product.price * factor).quantize(Decimal(1), rounding=ROUND_HALF_UP)
            for product in products
        }
        too_low = [p.sku for p in products if new_prices[p.id] < MIN_PRICE]
        if too_low:
            raise ActionRefused(
                _say(
                    request,
                    t(
                        "A price cannot go below 1,000 som: {skus}.",
                        "Narx 1 000 so'mdan past bo'lishi mumkin emas: {skus}.",
                        "Цена не может быть ниже 1 000 сум: {skus}.",
                    ),
                    skus=", ".join(too_low[:5]),
                )
            )
        for product in products:
            product.price = new_prices[product.id]
        return _say(
            request,
            t(
                "{n} price(s) reduced by {p}%.",
                "{n} ta narx {p}% ga tushirildi.",
                "Снижено цен на {p}%: {n}.",
            ),
            n=len(products),
            p=percent,
        )

    apply.__name__ = f"discount_{percent}"
    return action(
        label=t(f"Discount {percent}%", f"{percent}% chegirma", f"Скидка {percent}%"),
        permission="discount",
        confirm=t(
            f"Reduce the selected prices by {percent}%?",
            f"Tanlangan narxlar {percent}% ga tushirilsinmi?",
            f"Снизить выбранные цены на {percent}%?",
        ),
    )(apply)


discount_10 = _discount(10)
discount_20 = _discount(20)


def _verification(verified: bool) -> object:
    label = (
        t("Verify", "Tasdiqlash", "Подтвердить")
        if verified
        else t("Remove verification", "Tasdiqni olib tashlash", "Снять подтверждение")
    )

    @action(label=label, permission="verify", placement="both")
    async def run(request: Request, _session: AsyncSession, sellers: Sequence[Seller]) -> str:
        for seller in sellers:
            seller.verified = verified
        return _say(
            request,
            t("{n} shop(s) updated.", "{n} ta do'kon yangilandi.", "Обновлено магазинов: {n}."),
            n=len(sellers),
        )

    run.__name__ = "verify" if verified else "unverify"
    return run


verify = _verification(True)
unverify = _verification(False)
