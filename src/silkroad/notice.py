"""The sign-in notice: demo accounts and the reset, in every admin language.

Shown by FastStudio above the sign-in form (``Admin(login_notice=...)``,
1.1, ADR-0031 §1) as plain text with its line breaks. It is public by
design: the demo credentials are meant to be read by every visitor.
"""

from __future__ import annotations

from silkroad.access import DEMO_ACCOUNTS

TEXT: dict[str, dict[str, str]] = {
    "en": {
        "intro": "Sign in with a demo account (username / password):",
        "admin": "all marketplace data",
        "seller": "only its own three shops",
        "viewer": "view and export only",
        "reset": "All data resets every {interval} minutes, and your changes and uploads "
        "are lost. Everything is fictional: do not enter real personal data.",
    },
    "uz": {
        "intro": "Demo akkaunt bilan kiring (login / parol):",
        "admin": "bozordagi barcha ma'lumotlar",
        "seller": "faqat o'zining uchta do'koni",
        "viewer": "faqat ko'rish va eksport",
        "reset": "Barcha ma'lumotlar har {interval} daqiqada tiklanadi, o'zgarishlar va "
        "yuklangan fayllar o'chadi. Hammasi to'qima: haqiqiy shaxsiy ma'lumot kiritmang.",
    },
    "ru": {
        "intro": "Войдите под демо-аккаунтом (логин / пароль):",
        "admin": "все данные маркетплейса",
        "seller": "только свои три магазина",
        "viewer": "только просмотр и экспорт",
        "reset": "Данные сбрасываются каждые {interval} минут, изменения и загрузки "
        "исчезнут. Всё вымышлено: не вводите настоящие личные данные.",
    },
}


def login_notice(interval_minutes: int) -> dict[str, str]:
    """The notice per locale, for a reset every ``interval_minutes``."""
    notices = {}
    for locale, text in TEXT.items():
        accounts = "\n".join(
            f"{a.username} / {a.password}: {text[a.username]}" for a in DEMO_ACCOUNTS
        )
        reset = text["reset"].format(interval=interval_minutes)
        notices[locale] = f"{text['intro']}\n{accounts}\n{reset}"
    return notices
