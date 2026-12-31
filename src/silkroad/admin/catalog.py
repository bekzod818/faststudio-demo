"""Regions, cities, sellers, categories, tags, products and promotions."""

from __future__ import annotations

from faststudio import ModelAdmin
from sqlalchemy import ColumnElement
from starlette.requests import Request

from silkroad import scope
from silkroad.actions import discount_10, discount_20, publish, unpublish, unverify, verify
from silkroad.i18n import PRODUCT_STATUS_LABELS, labels, t
from silkroad.models import (
    Category,
    City,
    Product,
    ProductImage,
    Promotion,
    Region,
    Seller,
    Tag,
)
from silkroad.storage import IMAGE


class RegionAdmin(ModelAdmin, model=Region):
    name = t("Region", "Viloyat", "Регион")
    name_plural = t("Regions", "Viloyatlar", "Регионы")
    icon = "map-pin"
    list_display = ("id", "name", "code")
    search_fields = ("name", "code")
    ordering = ("name",)
    column_labels = labels("name", "code")
    related = ("cities",)


class CityAdmin(ModelAdmin, model=City):
    name = t("City", "Shahar", "Город")
    name_plural = t("Cities", "Shaharlar", "Города")
    icon = "building-2"
    list_display = ("id", "name", "region_id")
    search_fields = ("name",)
    ordering = ("name",)
    column_labels = labels("name", "region_id")


class SellerAdmin(ModelAdmin, model=Seller):
    name = t("Seller", "Sotuvchi", "Продавец")
    name_plural = t("Sellers", "Sotuvchilar", "Продавцы")
    icon = "users"
    list_display = ("id", "name", "region_id", "verified", "created_at")
    search_fields = ("name", "slug")
    list_filter = ("verified", "region_id")
    ordering = ("name",)
    #: The owning account is set by the marketplace (seed) and never shown, so
    #: visitors cannot take shops away from the shared seller account.
    exclude = ("owner_id",)
    #: Verification is the marketplace's call: only the Verify actions change it.
    readonly_fields = ("verified", "created_at")
    column_labels = labels(
        "name", "slug", "region_id", "verified", "logo", "description", "created_at"
    )
    help_texts = {
        "verified": t(
            "Verified sellers passed the marketplace's document check.",
            "Tasdiqlangan sotuvchilar marketpleys hujjat tekshiruvidan o'tgan.",
            "Проверенные продавцы прошли проверку документов маркетплейса.",
        ),
    }
    widgets = {"description": "textarea"}
    uploads = {"logo": IMAGE}
    related = ("products",)
    #: Holders see every shop; everyone else sees only the shops they own.
    extra_permissions = {
        "see_all": "See every seller's shops, products, orders and reviews",
        "verify": "Mark shops as verified",
    }
    actions = (verify, unverify)

    @classmethod
    async def visible_rows(cls, request: Request) -> ColumnElement[bool] | None:
        return await scope.seller_rows(request)


class CategoryAdmin(ModelAdmin, model=Category):
    name = t("Category", "Kategoriya", "Категория")
    name_plural = t("Categories", "Kategoriyalar", "Категории")
    icon = "folder"
    list_display = ("id", "name", "parent_id")
    search_fields = ("name",)
    ordering = ("name",)
    column_labels = labels("name", "parent_id", "description")
    widgets = {"description": "textarea"}
    related = ("children",)


class TagAdmin(ModelAdmin, model=Tag):
    name = t("Tag", "Teg", "Тег")
    name_plural = t("Tags", "Teglar", "Теги")
    icon = "tag"
    list_display = ("id", "name")
    search_fields = ("name",)
    ordering = ("name",)
    column_labels = labels("name")
    actions = ("delete_selected",)


class ProductAdmin(ModelAdmin, model=Product):
    name = t("Product", "Mahsulot", "Товар")
    name_plural = t("Products", "Mahsulotlar", "Товары")
    icon = "package"
    list_display = ("id", "name", "sku", "seller_id", "status", "price", "stock", "units_sold")
    search_fields = ("name", "sku")
    list_filter = ("status", "seller_id", "category_id", "stock", "created_at")
    ordering = ("-created_at",)
    #: Status changes only through the Publish and Unpublish actions and their rules.
    readonly_fields = ("status", "units_sold", "published_at", "created_at")
    many_to_many = ("tags",)
    choice_labels = {"status": PRODUCT_STATUS_LABELS}
    column_labels = labels(
        "name",
        "sku",
        "seller_id",
        "category_id",
        "status",
        "price",
        "stock",
        "units_sold",
        "attributes",
        "image",
        "color",
        "description",
        "published_at",
        "created_at",
        "tags",
    )
    help_texts = {
        "sku": t(
            "Stock keeping unit, unique across the marketplace.",
            "Marketpleys bo'yicha yagona artikul.",
            "Артикул, уникальный по всему маркетплейсу.",
        ),
        "price": t(
            "Whole Uzbek som, no tiyin.",
            "Butun so'mda, tiyinsiz.",
            "В целых сумах, без тийинов.",
        ),
        "attributes": t(
            'Up to 20 flat attributes, e.g. {"material": "clay", "width_cm": 30}.',
            'Ko\'pi bilan 20 ta xususiyat, masalan {"material": "loy", "width_cm": 30}.',
            'До 20 характеристик, например {"material": "глина", "width_cm": 30}.',
        ),
        "color": t(
            "The product's main color as #rrggbb.",
            "Mahsulotning asosiy rangi, #rrggbb ko'rinishida.",
            "Основной цвет товара в виде #rrggbb.",
        ),
        "published_at": t(
            "Set by the Publish action.",
            "Nashr qilish amali belgilaydi.",
            "Заполняется действием «Опубликовать».",
        ),
    }
    widgets = {"color": "color", "description": "textarea", "attributes": "code"}
    uploads = {"image": IMAGE}
    related = ("images", "reviews", "order_items")
    extra_permissions = {
        "publish": "Publish and unpublish products",
        "discount": "Apply a fixed discount to products",
    }
    can_export = True
    actions = (publish, unpublish, discount_10, discount_20)

    @classmethod
    async def visible_rows(cls, request: Request) -> ColumnElement[bool] | None:
        return await scope.product_rows(request)


class ProductImageAdmin(ModelAdmin, model=ProductImage):
    name = t("Product image", "Mahsulot rasmi", "Фото товара")
    name_plural = t("Product images", "Mahsulot rasmlari", "Фото товаров")
    icon = "image"
    list_display = ("id", "product_id", "caption", "position")
    search_fields = ("caption",)
    ordering = ("product_id", "position")
    column_labels = labels("caption", "product_id", "image", "position")
    uploads = {"image": IMAGE}

    @classmethod
    async def visible_rows(cls, request: Request) -> ColumnElement[bool] | None:
        return await scope.product_image_rows(request)


class PromotionAdmin(ModelAdmin, model=Promotion):
    name = t("Promotion", "Aksiya", "Акция")
    name_plural = t("Promotions", "Aksiyalar", "Акции")
    icon = "credit-card"
    list_display = ("id", "code", "name", "discount_percent", "valid_from", "valid_to", "active")
    search_fields = ("code", "name")
    list_filter = ("active", "valid_from")
    ordering = ("-valid_from",)
    many_to_many = ("products",)
    column_labels = labels(
        "code", "name", "discount_percent", "valid_from", "valid_to", "active", "products"
    )
    help_texts = {"discount_percent": t("1 to 90.", "1 dan 90 gacha.", "От 1 до 90.")}
    actions = ("delete_selected",)


CATALOG_ADMINS: tuple[type[ModelAdmin], ...] = (
    RegionAdmin,
    CityAdmin,
    SellerAdmin,
    CategoryAdmin,
    TagAdmin,
    ProductAdmin,
    ProductImageAdmin,
    PromotionAdmin,
)
