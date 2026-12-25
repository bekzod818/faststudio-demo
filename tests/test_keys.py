"""Deployment secrets are generated once, random, and never overwritten."""

from __future__ import annotations

from pathlib import Path

from silkroad.keys import NAMES, ensure_keys


def test_keys_are_created_once(tmp_path: Path) -> None:
    directory = tmp_path / "keys"
    assert ensure_keys(directory) == list(NAMES)
    first = {name: (directory / name).read_text() for name in NAMES}
    assert len(set(first.values())) == len(NAMES)
    assert all(len(value) >= 40 for value in first.values())
    assert len(first["secret_key"]) >= 64
    assert ensure_keys(directory) == []
    assert {name: (directory / name).read_text() for name in NAMES} == first


def test_a_missing_key_is_added(tmp_path: Path) -> None:
    ensure_keys(tmp_path)
    (tmp_path / "app_password").unlink()
    assert ensure_keys(tmp_path) == ["app_password"]
