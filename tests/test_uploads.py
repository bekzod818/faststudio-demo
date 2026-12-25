"""Uploads: images only, 1 MB each, a global quota; served back to viewers."""

from __future__ import annotations

import asyncio
import io
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from faststudio.storage import StorageUnavailable
from PIL import Image
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from silkroad.storage import QuotaStorage, directory_size
from tests.conftest import Client, demo_password
from tests.factories import make_catalog


def png(size: int = 32) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (size, size), (11, 110, 138)).save(buffer, format="PNG")
    return buffer.getvalue()


async def _upload(client: Client, field_path: str, body: bytes, name: str) -> int:
    response = await client.http.post(
        f"/admin/api/v1/models/{field_path}/upload",
        content=body,
        headers={**client.csrf(), "X-FastStudio-Filename": name},
    )
    return response.status_code


async def _login(client: Client, username: str) -> None:
    assert (await client.login(username, demo_password(username))).status_code == 200


async def test_image_upload_round_trip(
    client: Client, demo: dict[str, int], db: async_sessionmaker[AsyncSession]
) -> None:
    catalog = await make_catalog(db, owners=(demo["seller"], None))
    await _login(client, "seller")
    response = await client.http.post(
        "/admin/api/v1/models/products/fields/image/upload",
        content=png(),
        headers={**client.csrf(), "X-FastStudio-Filename": "bowl.png"},
    )
    assert response.status_code == 201, response.text
    token = response.json()["token"]
    path = f"/models/products/items/{catalog.products[0]}"
    assert (await client.send("PATCH", path, {"image": token})).status_code == 200
    file = await client.get(f"{path}/files/image")
    assert file.status_code == 200
    assert file.content == png()


@pytest.mark.parametrize(
    ("body", "name", "status"),
    [
        (b"<svg xmlns='http://www.w3.org/2000/svg'/>", "x.svg", 422),
        (b"%PDF-1.7 not an image", "x.pdf", 422),
        (b"MZ\x90\x00", "x.exe", 422),
        (b"", "empty.png", 422),
        (png(1200) + b"\0" * 1_000_001, "big.png", 413),
    ],
)
async def test_only_small_images(
    client: Client, demo: dict[str, int], body: bytes, name: str, status: int
) -> None:
    await _login(client, "seller")
    assert await _upload(client, "products/fields/image", body, name) == status


async def test_viewer_cannot_upload(client: Client, demo: dict[str, int]) -> None:
    await _login(client, "viewer")
    assert await _upload(client, "products/fields/image", png(), "x.png") == 403


async def _chunks(*parts: bytes) -> AsyncIterator[bytes]:
    for part in parts:
        yield part


async def test_quota_refuses_when_full(tmp_path: Path) -> None:
    storage = QuotaStorage(tmp_path, quota_bytes=100, max_file_bytes=60)
    await storage.save("a" * 32 + "/one.png", _chunks(b"x" * 60))
    with pytest.raises(StorageUnavailable):
        await storage.save("b" * 32 + "/two.png", _chunks(b"y" * 30, b"y" * 30))
    assert directory_size(tmp_path) == 60  # nothing kept from the refused file
    await storage.save("c" * 32 + "/three.png", _chunks(b"z" * 40))
    assert directory_size(tmp_path) == 100
    with pytest.raises(StorageUnavailable):
        await storage.save("d" * 32 + "/four.png", _chunks(b"w"))


async def test_quota_answers_503_over_http(
    client: Client, demo: dict[str, int], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from silkroad import storage as module

    monkeypatch.setattr(module, "directory_size", lambda _root: 10**12)
    await _login(client, "seller")
    assert await _upload(client, "products/fields/image", png(), "x.png") == 503


def test_quota_must_be_positive(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="quota"):
        QuotaStorage(tmp_path, quota_bytes=0)
    with pytest.raises(ValueError, match="quota"):
        QuotaStorage(tmp_path, quota_bytes=10, max_file_bytes=11)


async def test_a_slow_upload_does_not_block_others(tmp_path: Path) -> None:
    storage = QuotaStorage(tmp_path, quota_bytes=100, max_file_bytes=40)
    release = asyncio.Event()

    async def slow() -> AsyncIterator[bytes]:
        yield b"s"
        await release.wait()  # a client sending one byte now and then
        yield b"s"

    stalled = asyncio.create_task(storage.save("a" * 32 + "/slow.png", slow()))
    await asyncio.sleep(0)
    await asyncio.wait_for(storage.save("b" * 32 + "/fast.png", _chunks(b"f" * 40)), 1)
    # The slow upload reserved 40 (its 1 written byte counts twice), 40 written: 19 left.
    with pytest.raises(StorageUnavailable):
        await storage.save("c" * 32 + "/third.png", _chunks(b"t" * 20))
    release.set()
    await stalled
    await storage.save("d" * 32 + "/fourth.png", _chunks(b"t" * 10))  # reservation released
