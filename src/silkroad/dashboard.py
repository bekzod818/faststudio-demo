"""Home page widgets (ADR-0024). Each admin sees them within their own scope."""

from __future__ import annotations

from faststudio.dashboard import Chart, Metric, RecentRecords

from silkroad.i18n import t
from silkroad.models import Customer, Order, OrderItem, Product

DASHBOARD = (
    Metric(Order, t("Orders", "Buyurtmalar", "Заказы")),
    Metric(
        Order,
        t("Delivered revenue, UZS", "Yetkazilgan tushum, so'm", "Выручка (доставлено), сум"),
        aggregate="sum",
        field="total",
        where={"status": "DELIVERED"},
    ),
    Metric(
        Product,
        t("Published products", "Nashr qilingan mahsulotlar", "Опубликованные товары"),
        where={"status": "PUBLISHED"},
    ),
    Metric(Customer, t("Customers", "Mijozlar", "Покупатели")),
    Chart(
        Order,
        t("Revenue per month, UZS", "Oylik tushum, so'm", "Выручка по месяцам, сум"),
        group_by="created_at",
        bucket="month",
        aggregate="sum",
        field="total",
        kind="line",
        limit=12,
    ),
    Chart(
        Order,
        t("Orders by status", "Buyurtmalar holati bo'yicha", "Заказы по статусам"),
        group_by="status",
    ),
    Chart(
        OrderItem,
        t("Top products by units sold", "Eng ko'p sotilgan mahsulotlar", "Топ товаров по продажам"),
        group_by="product_id",
        aggregate="sum",
        field="quantity",
        limit=10,
    ),
    Chart(
        Customer,
        t("New customers per month", "Oylik yangi mijozlar", "Новые покупатели по месяцам"),
        group_by="created_at",
        bucket="month",
        limit=12,
    ),
    RecentRecords(
        Order,
        t("Latest orders", "So'nggi buyurtmalar", "Последние заказы"),
        ordering=["-created_at"],
        fields=["number", "customer_id", "status", "total"],
    ),
)
