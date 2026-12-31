"""Uploads: images only, 1 MB each, a total quota (FastStudio 1.1); served back to viewers."""

from __future__ import annotations

import io
from dataclasses import replace
from pathlib import Path

import pytest
from PIL import Image
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from silkroad.settings import Settings
from tests.conftest import Client, client_at, demo_password, running, with_demo_accounts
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


async def test_quota_refuses_with_507_and_keeps_nothing(
    settings: Settings, db: async_sessionmaker[AsyncSession], tmp_path: Path
) -> None:
    image = png()
    quota = len(image) + len(image) // 2  # room for one image, not two
    async with running(replace(settings, uploads_dir=tmp_path, upload_quota_bytes=quota)) as app:
        await with_demo_accounts(app, db)
        seller = client_at(app, "203.0.113.20")
        async with seller.http:
            await _login(seller, "seller")
            assert await _upload(seller, "products/fields/image", image, "one.png") == 201
            response = await seller.http.post(
                "/admin/api/v1/models/products/fields/image/upload",
                content=image,
                headers={**seller.csrf(), "X-FastStudio-Filename": "two.png"},
            )
            assert response.status_code == 507
            assert response.json()["error"]["code"] == "storage_full"
    assert _stored_sizes(tmp_path) == [len(image)]


def _stored_sizes(root: Path) -> list[int]:
    """Sizes of the stored files (not FastStudio's quota files at the root)."""
    return [p.stat().st_size for p in root.rglob("*") if p.is_file() and p.parent != root]
