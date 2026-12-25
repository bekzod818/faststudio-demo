"""Uploads: images only, 1 MB each, and a global quota on the upload directory.

FastStudio 1.0 has no quota option, so ``QuotaStorage`` wraps ``LocalStorage``
and refuses a save once the directory holds ``quota_bytes`` (counting the
file as it streams in). FastStudio answers that refusal with ``503``
(``StorageUnavailable``); the reset restores the directory every 30 minutes.
"""

from __future__ import annotations

import asyncio
import os
from collections.abc import AsyncIterator
from datetime import datetime
from pathlib import Path

from faststudio.storage import LocalStorage, StorageUnavailable, Upload

#: Every image field of the demo: PNG, JPEG, GIF or WebP judged by content.
IMAGE = Upload(kind="image", max_bytes=1_000_000)


def directory_size(root: Path) -> int:
    """Bytes in regular files under ``root`` (symlinks are not followed)."""
    total = 0
    for directory, _dirs, files in os.walk(root, followlinks=False):
        for name in files:
            path = Path(directory) / name
            try:
                stat = path.lstat()
            except FileNotFoundError:
                continue
            if path.is_file() and not path.is_symlink():
                total += stat.st_size
    return total


class QuotaStorage:
    """A ``Storage`` that delegates to ``LocalStorage`` within a byte quota."""

    def __init__(self, root: Path, quota_bytes: int) -> None:
        if quota_bytes <= 0:
            raise ValueError("quota_bytes must be positive")
        self._root = root
        self._quota = quota_bytes
        self._inner = LocalStorage(root)
        self._lock = asyncio.Lock()

    async def save(self, key: str, chunks: AsyncIterator[bytes]) -> None:
        async with self._lock:  # one upload at a time keeps the count honest
            used = await asyncio.to_thread(directory_size, self._root)
            if used >= self._quota:
                raise StorageUnavailable("upload quota reached")
            await self._inner.save(key, self._counted(chunks, self._quota - used))

    @staticmethod
    async def _counted(chunks: AsyncIterator[bytes], room: int) -> AsyncIterator[bytes]:
        written = 0
        async for chunk in chunks:
            written += len(chunk)
            if written > room:
                raise StorageUnavailable("upload quota reached")
            yield chunk

    async def open(self, key: str) -> AsyncIterator[bytes]:
        return await self._inner.open(key)

    async def delete(self, key: str) -> None:
        await self._inner.delete(key)

    def keys(self) -> AsyncIterator[tuple[str, datetime]]:
        """Every stored key, for ``faststudio pruneuploads``."""
        return self._inner.keys()
