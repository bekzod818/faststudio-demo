"""The ASGI application: a small host app with the FastStudio admin at /admin."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import RedirectResponse
from faststudio import Admin, InMemoryRateLimiter
from faststudio.contrib.audit import DatabaseAuditSink, audit_admin
from faststudio.contrib.auth import DatabaseAuthBackend
from faststudio.contrib.sessions import DatabaseSessionStore
from faststudio.storage import LocalStorage
from faststudio.theme import Theme

from silkroad.access import DEMO_ACCOUNTS
from silkroad.admin.accounts import ACCOUNT_ADMINS
from silkroad.admin.catalog import CATALOG_ADMINS
from silkroad.admin.sales import SALES_ADMINS
from silkroad.dashboard import DASHBOARD
from silkroad.db import audit, auth, make_engine, make_session_maker, sessions
from silkroad.headers import HostSecurityHeaders
from silkroad.notice import login_notice
from silkroad.settings import Settings
from silkroad.types import FIELD_ADAPTERS

TITLE = {
    "en": "Silk Road Market · demo",
    "uz": "Silk Road Market · demo",
    "ru": "Silk Road Market · демо",
}


class AuditAdmin(audit_admin(audit)):  # type: ignore[misc]
    """The audit log without visitor IP addresses or typed usernames.

    Every visitor can sign in as ``admin``, so the log must not show other
    visitors' addresses, or what they typed into the username field of a
    failed sign-in (perhaps a real e-mail address).
    """

    exclude = ("client", "submitted_username")


#: Signed-in visitors who stop clicking are signed out after this long.
IDLE_TIMEOUT = timedelta(minutes=15)
#: Enough for every order of the seeded year in one file.
MAX_EXPORT_ROWS = 25_000
BRANDING = Path(__file__).parent / "branding"
#: Samarkand turquoise; both colors meet FastStudio's 4.5:1 contrast check.
THEME = Theme(
    primary="#0b6e8a",
    primary_dark="#4fc3d9",
    logo=BRANDING / "mark.svg",
    logo_dark=BRANDING / "mark-dark.svg",
    favicon=BRANDING / "favicon.png",
)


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

    @app.get("/", include_in_schema=False)
    async def home() -> RedirectResponse:
        # The sign-in page shows the demo accounts (login_notice).
        return RedirectResponse("/admin/", status_code=302)

    app.add_middleware(HostSecurityHeaders)
    settings.uploads_dir.mkdir(parents=True, exist_ok=True)

    admin = Admin(
        app,
        session_maker=session_maker,
        # The shared demo accounts are protected (ADR-0031 §2): nobody can change
        # their row, groups, password or sessions. The users, groups and
        # permissions admins are registered read-only by silkroad.admin.accounts.
        auth_backend=DatabaseAuthBackend(
            auth,
            register_admins=False,
            protected_usernames=tuple(a.username for a in DEMO_ACCOUNTS),
        ),
        title=TITLE,
        login_notice=login_notice(settings.reset_interval_minutes),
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
        # Per client address (IPv6 per /64), behind Caddy's X-Forwarded-For.
        # In memory: the app runs one uvicorn worker (docs/safety.md).
        write_rate_limiter=InMemoryRateLimiter(
            max_attempts=settings.write_limit, window_seconds=settings.write_window_seconds
        ),
        export_rate_limiter=InMemoryRateLimiter(
            max_attempts=settings.export_limit, window_seconds=settings.write_window_seconds
        ),
        storage=LocalStorage(settings.uploads_dir, quota_bytes=settings.upload_quota_bytes),
        theme=THEME,
    )
    for model_admin in (*CATALOG_ADMINS, *SALES_ADMINS, *ACCOUNT_ADMINS):
        admin.register(model_admin)
    admin.register(AuditAdmin)
    app.state.admin = admin
    app.state.session_maker = session_maker
    return app
