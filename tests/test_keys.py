"""Deployment secrets are generated once, random, split by who needs them."""

from __future__ import annotations

from pathlib import Path

from silkroad.keys import APP_KEYS, DB_KEYS, ensure_keys


def _read(directory: Path) -> dict[str, str]:
    return {p.name: p.read_text() for p in sorted(directory.iterdir())}


def test_keys_are_created_once_and_split(tmp_path: Path) -> None:
    app, db = tmp_path / "app", tmp_path / "db"
    ensure_keys(app, db)
    assert set(_read(app)) == set(APP_KEYS) == {"secret_key", "app_password"}
    assert set(_read(db)) == set(DB_KEYS)
    # The app never gets the superuser or the reset role's password.
    assert not {"postgres_password", "reset_password"} & set(_read(app))
    assert _read(app)["app_password"] == _read(db)["app_password"]
    values = {*_read(app).values(), *_read(db).values()}
    assert len(values) == 4
    assert all(len(value) >= 40 for value in values)
    assert len(_read(app)["secret_key"]) >= 64
    first = (_read(app), _read(db))
    assert ensure_keys(app, db) == []
    assert (_read(app), _read(db)) == first


def test_a_missing_key_is_added(tmp_path: Path) -> None:
    app, db = tmp_path / "app", tmp_path / "db"
    ensure_keys(app, db)
    (db / "reset_password").unlink()
    assert ensure_keys(app, db) == ["db/reset_password"]
