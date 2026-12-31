"""Generate the deployment's random secrets once: python -m silkroad.keys APP_DIR DB_DIR

APP_DIR (mounted by the web app) gets ``secret_key`` and ``app_password``.
DB_DIR (mounted by PostgreSQL and the reset jobs only) gets
``postgres_password``, ``reset_password`` and the same ``app_password``. The
web app therefore never holds a password that can create databases or act
as the superuser. Files are only created, never overwritten. They are
readable inside their volume (0644) because PostgreSQL's entrypoint reads
them as its own user; only the demo's containers mount the volumes
(docs/deployment.md). Nothing secret is ever in the repository.
"""

from __future__ import annotations

import os
import secrets
import sys
from pathlib import Path

APP_KEYS = ("secret_key", "app_password")
DB_KEYS = ("postgres_password", "reset_password", "app_password")


def _token(name: str) -> str:
    return secrets.token_urlsafe(48 if name == "secret_key" else 32)


def _create(path: Path, value: str) -> bool:
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    except FileExistsError:
        return False
    with os.fdopen(fd, "w") as file:
        file.write(value)
    return True


def ensure_keys(app_dir: Path, db_dir: Path) -> list[str]:
    """Create missing key files; return them as ``app/<name>`` or ``db/<name>``."""
    for directory in (app_dir, db_dir):
        directory.mkdir(mode=0o755, parents=True, exist_ok=True)
    created = []
    shared = db_dir / "app_password"
    if _create(shared, _token("app_password")):
        created.append("db/app_password")
    for name in DB_KEYS:
        if name != "app_password" and _create(db_dir / name, _token(name)):
            created.append(f"db/{name}")
    if _create(app_dir / "app_password", shared.read_text()):
        created.append("app/app_password")
    if _create(app_dir / "secret_key", _token("secret_key")):
        created.append("app/secret_key")
    return created


def main() -> None:  # pragma: no cover - thin CLI
    created = ensure_keys(Path(sys.argv[1]), Path(sys.argv[2]))
    print(f"created: {', '.join(created) or 'nothing (all keys exist)'}")


if __name__ == "__main__":  # pragma: no cover
    main()
