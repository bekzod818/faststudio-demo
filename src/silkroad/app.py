"""The ASGI application: a small host app with the FastStudio admin at /admin."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import timedelta

from fastapi import FastAPI
from faststudio import Admin
from faststudio.contrib.audit import DatabaseAuditSink, audit_admin
from faststudio.contrib.sessions import DatabaseSessionStore

from silkroad.admin.accounts import ACCOUNT_ADMINS
from silkroad.admin.catalog import CATALOG_ADMINS
from silkroad.admin.sales import SALES_ADMINS
from silkroad.auth import DemoAuthBackend
from silkroad.dashboard import DASHBOARD
from silkroad.db import audit, auth, make_engine, make_session_maker, sessions
from silkroad.settings import Settings
from silkroad.types import FIELD_ADAPTERS

TITLE = {
    "en": "Silk Road Market · demo",
    "uz": "Silk Road Market · demo",
    "ru": "Silk Road Market · демо",
}
#: Signed-in visitors who stop clicking are signed out after this long.
IDLE_TIMEOUT = timedelta(minutes=15)
#: Enough for every order of the seeded year in one file.
MAX_EXPORT_ROWS = 25_000


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    engine = make_engine(settings.database_url)
    session_maker = make_session_maker(engine)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        try:
            yield
        finally:
            await engine.dispose()

    app = FastAPI(
        title="Silk Road Market",
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )

    @app.get("/healthz", include_in_schema=False)
    async def healthz() -> dict[str, str]:
        return {"status": "ok"}

    admin = Admin(
        app,
        session_maker=session_maker,
        auth_backend=DemoAuthBackend(auth),
        title=TITLE,
        secure_cookies=settings.secure_cookies,
        session_store=DatabaseSessionStore(sessions, session_maker),
        session_idle_timeout=IDLE_TIMEOUT,
        audit_log=DatabaseAuditSink(audit),
        locales=("en", "uz", "ru"),
        default_locale="en",
        field_adapters=FIELD_ADAPTERS,
        # Creates missing permission rows on the first admin request; the
        # seeded snapshot already has them, so in production this is a no-op.
        sync_permissions_on_startup=True,
        dashboard=DASHBOARD,
        max_export_rows=MAX_EXPORT_ROWS,
    )
    for model_admin in (*CATALOG_ADMINS, *SALES_ADMINS, *ACCOUNT_ADMINS):
        admin.register(model_admin)
    admin.register(audit_admin(audit))
    app.state.admin = admin
    app.state.session_maker = session_maker
    return app
