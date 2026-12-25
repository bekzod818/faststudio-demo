"""The public landing page: demo credentials and the reset notice.

FastStudio 1.0 cannot show extra text on its sign-in page, so visitors start
here. Server-rendered HTML, no scripts; its own strict CSP.
"""

from __future__ import annotations

from datetime import UTC, datetime
from html import escape
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from silkroad.access import DEMO_ACCOUNTS
from silkroad.i18n import LOCALES
from silkroad.schedule import next_run

HERE = Path(__file__).parent
CSP = (
    "default-src 'none'; style-src 'self'; img-src 'self'; base-uri 'none'; "
    "form-action 'none'; frame-ancestors 'none'"
)

TEXT: dict[str, dict[str, str]] = {
    "en": {
        "title": "Silk Road Market: FastStudio live demo",
        "lead": "A marketplace of Uzbek handicrafts built with FastStudio, a modern admin "
        "studio for FastAPI and SQLAlchemy 2.0. Every shop, customer and order is fictional.",
        "banner": "All data resets every {interval} minutes. Next reset: {at} UTC "
        "(in {minutes} min). Your changes and uploads will be gone.",
        "account": "Account",
        "password": "Password",
        "can": "What it shows",
        "admin": "Broad rights over all marketplace data and the audit log; cannot change "
        "users, groups or permissions.",
        "seller": "Row-level visibility: sees only its own three shops, their products, "
        "orders and reviews.",
        "viewer": "View and export only.",
        "open": "Open the admin",
        "note": "Demo accounts cannot be changed. Please do not enter real personal data.",
        "source": "Source code",
    },
    "uz": {
        "title": "Silk Road Market: FastStudio jonli demosi",
        "lead": "FastAPI va SQLAlchemy 2.0 uchun zamonaviy admin studiya FastStudio bilan "
        "qurilgan o'zbek hunarmandchiligi bozori. Barcha do'kon, mijoz va buyurtmalar to'qima.",
        "banner": "Barcha ma'lumotlar har {interval} daqiqada tiklanadi. Keyingi tiklash: "
        "{at} UTC ({minutes} daqiqadan keyin). O'zgarishlar va yuklangan fayllar o'chadi.",
        "account": "Akkaunt",
        "password": "Parol",
        "can": "Nimani ko'rsatadi",
        "admin": "Bozordagi barcha ma'lumotlar va audit jurnali ustida keng huquqlar; "
        "foydalanuvchi, guruh va ruxsatlarni o'zgartira olmaydi.",
        "seller": "Qator darajasidagi ko'rinish: faqat o'zining uchta do'koni, ularning "
        "mahsulotlari, buyurtmalari va sharhlarini ko'radi.",
        "viewer": "Faqat ko'rish va eksport.",
        "open": "Admin panelni ochish",
        "note": "Demo akkauntlarni o'zgartirib bo'lmaydi. Haqiqiy shaxsiy ma'lumot kiritmang.",
        "source": "Manba kodi",
    },
    "ru": {
        "title": "Silk Road Market: живое демо FastStudio",
        "lead": "Маркетплейс узбекских ремёсел на FastStudio, современной админ-студии для "
        "FastAPI и SQLAlchemy 2.0. Все магазины, покупатели и заказы вымышлены.",
        "banner": "Данные сбрасываются каждые {interval} минут. Следующий сброс: {at} UTC "
        "(через {minutes} мин). Ваши изменения и загрузки исчезнут.",
        "account": "Аккаунт",
        "password": "Пароль",
        "can": "Что показывает",
        "admin": "Широкие права на все данные маркетплейса и журнал аудита; не может менять "
        "пользователей, группы и права.",
        "seller": "Видимость на уровне строк: видит только свои три магазина, их товары, "
        "заказы и отзывы.",
        "viewer": "Только просмотр и экспорт.",
        "open": "Открыть админку",
        "note": "Демо-аккаунты изменить нельзя. Не вводите настоящие личные данные.",
        "source": "Исходный код",
    },
}
LANGUAGE_NAMES = {"en": "English", "uz": "O'zbekcha", "ru": "Русский"}


def _locale(request: Request) -> str:
    asked = request.query_params.get("lang")
    if asked in LOCALES:
        return asked
    header = request.headers.get("accept-language", "")[:256].lower()
    for part in header.split(","):
        tag = part.split(";", 1)[0].strip().split("-", 1)[0]
        if tag in LOCALES:
            return tag
    return "en"


def render(locale: str, interval_minutes: int, now: datetime) -> str:
    text = TEXT[locale]
    upcoming = next_run(now, interval_minutes)
    minutes = max(1, round((upcoming - now).total_seconds() / 60))
    banner = text["banner"].format(
        interval=interval_minutes, at=upcoming.strftime("%H:%M"), minutes=minutes
    )
    rows = "".join(
        f"<tr><td><code>{escape(a.username)}</code></td><td><code>{escape(a.password)}</code>"
        f"</td><td>{escape(text[a.username])}</td></tr>"
        for a in DEMO_ACCOUNTS
    )
    languages = "".join(
        f'<a href="/?lang={code}" lang="{code}"'
        + (' aria-current="true"' if code == locale else "")
        + f">{escape(name)}</a>"
        for code, name in LANGUAGE_NAMES.items()
    )
    return f"""<!doctype html>
<html lang="{locale}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(text["title"])}</title>
<link rel="icon" href="/brand/favicon.png">
<link rel="stylesheet" href="/assets/landing.css">
</head>
<body>
<main>
<header>
<img src="/brand/logo.svg" alt="Silk Road Market">
<nav class="lang" aria-label="Language">{languages}</nav>
</header>
<h1>{escape(text["title"])}</h1>
<p class="lead">{escape(text["lead"])}</p>
<p class="banner" role="status">{escape(banner)}</p>
<table>
<thead><tr><th scope="col">{escape(text["account"])}</th><th scope="col">{
        escape(text["password"])
    }</th><th scope="col">{escape(text["can"])}</th></tr></thead>
<tbody>{rows}</tbody>
</table>
<a class="button" href="/admin/">{escape(text["open"])} →</a>
<footer>
<p>{escape(text["note"])}</p>
<p><a href="https://github.com/bekzod818/faststudio">FastStudio</a> ·
<a href="https://pypi.org/project/faststudio/">PyPI</a> ·
<a href="https://github.com/bekzod818/faststudio-demo">{escape(text["source"])}</a></p>
</footer>
</main>
</body>
</html>
"""


def make_router(interval_minutes: int) -> APIRouter:
    router = APIRouter()

    @router.get("/", include_in_schema=False)
    async def landing(request: Request) -> HTMLResponse:
        locale = _locale(request)
        html = render(locale, interval_minutes, datetime.now(UTC))
        return HTMLResponse(
            html,
            headers={
                "Content-Security-Policy": CSP,
                "X-Content-Type-Options": "nosniff",
                "X-Frame-Options": "DENY",
                "Referrer-Policy": "same-origin",
                "Cache-Control": "no-store",
                "Content-Language": locale,
                "Vary": "Accept-Language",
            },
        )

    return router
