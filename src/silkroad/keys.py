"""Generate the deployment's random secrets once: python -m silkroad.keys DIR

Writes secret_key, postgres_password, app_password and reset_password into
DIR unless they exist. Nothing secret is ever in the repository. The files
are world-readable inside the Docker volume (0644) because PostgreSQL's
entrypoint reads them as its own user; only the demo's containers mount
that volume (docs/deploy.md).
"""

from __future__ import annotations

import os
import secrets
import sys
from pathlib import Path

NAMES = ("secret_key", "postgres_password", "app_password", "reset_password")


def ensure_keys(directory: Path) -> list[str]:
    """Create missing key files; return the names created."""
    directory.mkdir(mode=0o755, parents=True, exist_ok=True)
    created = []
    for name in NAMES:
        path = directory / name
        if path.exists():
            continue
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
        with os.fdopen(fd, "w") as file:
            file.write(secrets.token_urlsafe(48 if name == "secret_key" else 32))
        created.append(name)
    return created


def main() -> None:  # pragma: no cover - thin CLI
    created = ensure_keys(Path(sys.argv[1]))
    print(f"created: {', '.join(created) or 'nothing (all keys exist)'}")


if __name__ == "__main__":  # pragma: no cover
    main()
