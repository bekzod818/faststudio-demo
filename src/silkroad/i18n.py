"""English, Uzbek (Latin) and Russian labels for models and fields (ADR-0025)."""

from __future__ import annotations

from collections.abc import Mapping

LOCALES = ("en", "uz", "ru")


def t(en: str, uz: str, ru: str) -> dict[str, str]:
    """One text in every locale the admin offers."""
    return {"en": en, "uz": uz, "ru": ru}


#: Field labels shared by every model that has the field.
FIELD_LABELS: Mapping[str, dict[str, str]] = {
    "name": t("Name", "Nomi", "Название"),
    "code": t("Code", "Kod", "Код"),
    "region_id": t("Region", "Viloyat", "Регион"),
    "slug": t("Slug", "Slug", "Слаг"),
    "owner_id": t("Owner account", "Egasi (akkaunt)", "Владелец (аккаунт)"),
    "verified": t("Verified", "Tasdiqlangan", "Проверен"),
    "logo": t("Logo", "Logotip", "Логотип"),
    "description": t("Description", "Tavsif", "Описание"),
    "created_at": t("Created", "Yaratilgan", "Создан"),
    "parent_id": t("Parent category", "Yuqori kategoriya", "Родительская категория"),
    "sku": t("SKU", "Artikul", "Артикул"),
    "seller_id": t("Seller", "Sotuvchi", "Продавец"),
    "category_id": t("Category", "Kategoriya", "Категория"),
    "status": t("Status", "Holat", "Статус"),
    "price": t("Price, UZS", "Narx, so'm", "Цена, сум"),
    "stock": t("Stock", "Qoldiq", "Остаток"),
    "units_sold": t("Units sold", "Sotilgan dona", "Продано, шт."),
    "attributes": t("Attributes", "Xususiyatlar", "Характеристики"),
    "image": t("Image", "Rasm", "Изображение"),
    "color": t("Main color", "Asosiy rang", "Основной цвет"),
    "published_at": t("Published", "Nashr qilingan", "Опубликован"),
    "tags": t("Tags", "Teglar", "Теги"),
    "caption": t("Caption", "Izoh", "Подпись"),
    "product_id": t("Product", "Mahsulot", "Товар"),
    "position": t("Position", "Tartib", "Порядок"),
    "email": t("Email", "E-pochta", "Эл. почта"),
    "phone": t("Phone", "Telefon", "Телефон"),
    "city_id": t("City", "Shahar", "Город"),
    "street": t("Street address", "Ko'cha, uy", "Улица, дом"),
    "customer_id": t("Customer", "Mijoz", "Покупатель"),
    "postal_code": t("Postal code", "Pochta indeksi", "Почтовый индекс"),
    "number": t("Number", "Raqam", "Номер"),
    "address_id": t("Delivery address", "Yetkazish manzili", "Адрес доставки"),
    "ship_from": t("Delivery from", "Yetkazish (dan)", "Доставка с"),
    "ship_to": t("Delivery until", "Yetkazish (gacha)", "Доставка до"),
    "total": t("Total, UZS", "Jami, so'm", "Итого, сум"),
    "note": t("Note", "Izoh", "Примечание"),
    "order_id": t("Order", "Buyurtma", "Заказ"),
    "quantity": t("Quantity", "Miqdor", "Количество"),
    "unit_price": t("Unit price, UZS", "Dona narxi, so'm", "Цена за шт., сум"),
    "line_total": t("Line total, UZS", "Qator jami, so'm", "Сумма строки, сум"),
    "title": t("Title", "Sarlavha", "Заголовок"),
    "rating": t("Rating", "Baho", "Оценка"),
    "text": t("Text", "Matn", "Текст"),
    "discount_percent": t("Discount, %", "Chegirma, %", "Скидка, %"),
    "valid_from": t("Valid from", "Boshlanishi", "Действует с"),
    "valid_to": t("Valid until", "Tugashi", "Действует до"),
    "active": t("Active", "Faol", "Активна"),
    "products": t("Products", "Mahsulotlar", "Товары"),
}


def labels(*fields: str) -> dict[str, dict[str, str]]:
    """``column_labels`` for the given fields of one model."""
    return {field: FIELD_LABELS[field] for field in fields}
