"""Customers, addresses, orders, order items and reviews."""

from __future__ import annotations

from faststudio import ModelAdmin
from sqlalchemy import ColumnElement
from starlette.requests import Request

from silkroad import scope
from silkroad.actions import mark_shipped
from silkroad.i18n import ORDER_STATUS_LABELS, labels, t
from silkroad.models import Address, Customer, Order, OrderItem, Review


class CustomerAdmin(ModelAdmin, model=Customer):
    name = t("Customer", "Mijoz", "Покупатель")
    name_plural = t("Customers", "Mijozlar", "Покупатели")
    icon = "user"
    list_display = ("id", "name", "email", "phone", "city_id", "created_at")
    search_fields = ("name", "email", "phone")
    list_filter = ("city_id", "created_at")
    ordering = ("-created_at",)
    readonly_fields = ("created_at",)
    column_labels = labels("name", "email", "phone", "city_id", "created_at")
    help_texts = {
        "phone": t(
            "Demo data: every customer is fictional.",
            "Demo ma'lumot: barcha mijozlar to'qima.",
            "Демо-данные: все покупатели вымышлены.",
        )
    }
    widgets = {"email": "email", "phone": "tel"}
    related = ("addresses", "orders")
    can_export = True
    #: Kept out of the audit log's before/after values (ADR-0016).
    audit_redact = ("phone", "email")

    @classmethod
    async def visible_rows(cls, request: Request) -> ColumnElement[bool] | None:
        return await scope.customer_rows(request)


class AddressAdmin(ModelAdmin, model=Address):
    name = t("Address", "Manzil", "Адрес")
    name_plural = t("Addresses", "Manzillar", "Адреса")
    icon = "map-pin"
    list_display = ("id", "street", "city_id", "customer_id", "postal_code")
    search_fields = ("street", "postal_code")
    ordering = ("id",)
    column_labels = labels("street", "customer_id", "city_id", "postal_code")

    @classmethod
    async def visible_rows(cls, request: Request) -> ColumnElement[bool] | None:
        return await scope.address_rows(request)


class OrderAdmin(ModelAdmin, model=Order):
    name = t("Order", "Buyurtma", "Заказ")
    name_plural = t("Orders", "Buyurtmalar", "Заказы")
    icon = "shopping-cart"
    list_display = ("id", "number", "customer_id", "status", "total", "created_at")
    search_fields = ("number",)
    list_filter = ("status", "customer_id", "total", "created_at")
    ordering = ("-created_at",)
    readonly_fields = ("number", "total", "created_at")
    choice_labels = {"status": ORDER_STATUS_LABELS}
    column_labels = labels(
        "number",
        "customer_id",
        "address_id",
        "status",
        "created_at",
        "ship_from",
        "ship_to",
        "total",
        "note",
    )
    help_texts = {
        "ship_from": t(
            "Start of the delivery window, local time.",
            "Yetkazish oralig'ining boshlanishi, mahalliy vaqt.",
            "Начало окна доставки, местное время.",
        ),
        "total": t(
            "Sum of the order's lines.",
            "Buyurtma qatorlari yig'indisi.",
            "Сумма позиций заказа.",
        ),
    }
    widgets = {"note": "textarea"}
    related = ("items",)
    extra_permissions = {"ship": "Mark paid orders as shipped"}
    can_export = True
    actions = (mark_shipped,)

    @classmethod
    async def visible_rows(cls, request: Request) -> ColumnElement[bool] | None:
        return await scope.order_rows(request)


class OrderItemAdmin(ModelAdmin, model=OrderItem):
    name = t("Order item", "Buyurtma qatori", "Позиция заказа")
    name_plural = t("Order items", "Buyurtma qatorlari", "Позиции заказа")
    icon = "box"
    list_display = ("order_id", "product_id", "quantity", "unit_price", "line_total")
    ordering = ("-order_id",)
    column_labels = labels("order_id", "product_id", "quantity", "unit_price", "line_total")

    @classmethod
    async def visible_rows(cls, request: Request) -> ColumnElement[bool] | None:
        return await scope.order_item_rows(request)


class ReviewAdmin(ModelAdmin, model=Review):
    name = t("Review", "Sharh", "Отзыв")
    name_plural = t("Reviews", "Sharhlar", "Отзывы")
    icon = "message-square"
    list_display = ("id", "title", "product_id", "rating", "created_at")
    search_fields = ("title",)
    list_filter = ("rating", "product_id", "created_at")
    ordering = ("-created_at",)
    readonly_fields = ("created_at",)
    column_labels = labels("title", "product_id", "customer_id", "rating", "text", "created_at")
    can_export = True
    actions = ("delete_selected",)

    @classmethod
    async def visible_rows(cls, request: Request) -> ColumnElement[bool] | None:
        return await scope.review_rows(request)

    widgets = {"text": "textarea"}


SALES_ADMINS: tuple[type[ModelAdmin], ...] = (
    CustomerAdmin,
    AddressAdmin,
    OrderAdmin,
    OrderItemAdmin,
    ReviewAdmin,
)
