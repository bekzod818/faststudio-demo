"""python -m silkroad.seed --uploads DIR [--scale full|small]"""

from __future__ import annotations

import argparse
import asyncio
import time
from pathlib import Path

from silkroad.app import create_app
from silkroad.db import make_engine, make_session_maker
from silkroad.seed import FULL, SMALL, seed, sync_permissions
from silkroad.settings import Settings


async def _main(uploads: Path, small: bool) -> float:
    settings = Settings.from_env()
    started = time.perf_counter()
    await sync_permissions(create_app(settings))
    engine = make_engine(settings.database_url)
    try:
        await seed(make_session_maker(engine), uploads, scale=SMALL if small else FULL)
    finally:
        await engine.dispose()
    return time.perf_counter() - started


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m silkroad.seed", description=__doc__)
    parser.add_argument("--uploads", type=Path, required=True, help="directory for images")
    parser.add_argument("--scale", choices=("full", "small"), default="full")
    args = parser.parse_args()
    elapsed = asyncio.run(_main(args.uploads, args.scale == "small"))
    print(f"seeded in {elapsed:.1f} s")


if __name__ == "__main__":
    main()
