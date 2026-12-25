"""Configuration comes only from environment variables."""

from pathlib import Path

import pytest

from silkroad.settings import Settings, SettingsError

SECRET = "x" * 48
BASE = {
    "FASTSTUDIO_SECRET_KEY": SECRET,
    "SILKROAD_DATABASE_URL": "postgresql+asyncpg://u:p@db:5432/silkroad",
}


def test_defaults() -> None:
    settings = Settings.from_env(BASE)
    assert settings.database_url == BASE["SILKROAD_DATABASE_URL"]
    assert settings.uploads_dir == Path("/data/uploads")
    assert settings.secure_cookies is True
    assert settings.reset_interval_minutes == 30
    assert settings.write_limit == 60
    assert settings.write_window_seconds == 600
    assert settings.upload_quota_bytes == 200 * 1024 * 1024


@pytest.mark.parametrize("missing", ["FASTSTUDIO_SECRET_KEY", "SILKROAD_DATABASE_URL"])
def test_required_variables(missing: str) -> None:
    env = {k: v for k, v in BASE.items() if k != missing}
    with pytest.raises(SettingsError, match=missing):
        Settings.from_env(env)


def test_short_secret_is_refused() -> None:
    with pytest.raises(SettingsError, match="FASTSTUDIO_SECRET_KEY"):
        Settings.from_env({**BASE, "FASTSTUDIO_SECRET_KEY": "short"})


def test_only_asyncpg_urls() -> None:
    with pytest.raises(SettingsError, match="postgresql\\+asyncpg"):
        Settings.from_env({**BASE, "SILKROAD_DATABASE_URL": "sqlite+aiosqlite:///x.db"})


@pytest.mark.parametrize(
    ("value", "expected"), [("false", False), ("0", False), ("true", True), ("1", True)]
)
def test_secure_cookies(value: str, expected: bool) -> None:
    assert Settings.from_env({**BASE, "SILKROAD_SECURE_COOKIES": value}).secure_cookies is expected


@pytest.mark.parametrize(
    "name",
    [
        "SILKROAD_RESET_INTERVAL_MINUTES",
        "SILKROAD_WRITE_LIMIT",
        "SILKROAD_WRITE_WINDOW_SECONDS",
        "SILKROAD_UPLOAD_QUOTA_BYTES",
    ],
)
@pytest.mark.parametrize("value", ["0", "-1", "abc"])
def test_positive_integers(name: str, value: str) -> None:
    with pytest.raises(SettingsError, match=name):
        Settings.from_env({**BASE, name: value})


def test_bad_boolean() -> None:
    with pytest.raises(SettingsError, match="SILKROAD_SECURE_COOKIES"):
        Settings.from_env({**BASE, "SILKROAD_SECURE_COOKIES": "maybe"})


def test_secret_not_in_repr() -> None:
    assert SECRET not in repr(Settings.from_env(BASE))
    assert "u:p@" not in repr(Settings.from_env(BASE))
