"""Settings, read only from environment variables (see .env.example)."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

MIN_SECRET_LENGTH = 32
_TRUE = frozenset({"1", "true", "yes", "on"})
_FALSE = frozenset({"0", "false", "no", "off"})


class SettingsError(ValueError):
    """A required variable is missing or a value is invalid."""


def _required(env: Mapping[str, str], name: str) -> str:
    value = env.get(name, "").strip()
    if not value:
        raise SettingsError(f"{name} is required")
    return value


def _positive_int(env: Mapping[str, str], name: str, default: int) -> int:
    raw = env.get(name)
    if raw is None or not raw.strip():
        return default
    try:
        value = int(raw)
    except ValueError:
        raise SettingsError(f"{name} must be a positive integer") from None
    if value <= 0:
        raise SettingsError(f"{name} must be a positive integer")
    return value


def _boolean(env: Mapping[str, str], name: str, default: bool) -> bool:
    raw = env.get(name)
    if raw is None or not raw.strip():
        return default
    value = raw.strip().lower()
    if value in _TRUE:
        return True
    if value in _FALSE:
        return False
    raise SettingsError(f"{name} must be true or false")


@dataclass(frozen=True, slots=True)
class Settings:
    """The demo's configuration. The secret key itself is read by FastStudio."""

    database_url: str = field(repr=False)
    uploads_dir: Path
    secure_cookies: bool
    reset_interval_minutes: int
    write_limit: int
    write_window_seconds: int
    upload_quota_bytes: int
    #: Exports per client per write window (each builds up to 25,000 rows).
    export_limit: int = 10

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> Settings:
        env = os.environ if env is None else env
        secret = _required(env, "FASTSTUDIO_SECRET_KEY")
        if len(secret) < MIN_SECRET_LENGTH:
            raise SettingsError(
                f"FASTSTUDIO_SECRET_KEY must be at least {MIN_SECRET_LENGTH} characters"
            )
        database_url = _required(env, "SILKROAD_DATABASE_URL")
        if not database_url.startswith("postgresql+asyncpg://"):
            raise SettingsError("SILKROAD_DATABASE_URL must be a postgresql+asyncpg:// URL")
        return cls(
            database_url=database_url,
            uploads_dir=Path(env.get("SILKROAD_UPLOADS_DIR") or "/data/uploads"),
            secure_cookies=_boolean(env, "SILKROAD_SECURE_COOKIES", True),
            reset_interval_minutes=_positive_int(env, "SILKROAD_RESET_INTERVAL_MINUTES", 30),
            write_limit=_positive_int(env, "SILKROAD_WRITE_LIMIT", 60),
            write_window_seconds=_positive_int(env, "SILKROAD_WRITE_WINDOW_SECONDS", 600),
            upload_quota_bytes=_positive_int(env, "SILKROAD_UPLOAD_QUOTA_BYTES", 200 * 1024 * 1024),
            export_limit=_positive_int(env, "SILKROAD_EXPORT_LIMIT", 10),
        )
