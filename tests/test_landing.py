"""The landing page: credentials, reset notice, languages and headers."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from silkroad.access import DEMO_ACCOUNTS
from silkroad.landing import render
from tests.conftest import Client


async def test_shows_every_demo_account(client: Client) -> None:
    page = await client.http.get("/")
    assert page.status_code == 200
    for account in DEMO_ACCOUNTS:
        assert f"<code>{account.username}</code>" in page.text
        assert f"<code>{account.password}</code>" in page.text
    assert 'href="/admin/"' in page.text
    assert "resets every 30 minutes" in page.text


def test_next_reset_time() -> None:
    html = render("en", 30, datetime(2026, 12, 25, 10, 14, tzinfo=UTC))
    assert "Next reset: 10:30 UTC (in 16 min)" in html


@pytest.mark.parametrize(
    ("query", "header", "expected"),
    [
        ("?lang=ru", "", "Данные сбрасываются"),
        ("?lang=uz", "", "har 30 daqiqada"),
        ("", "uz-Latn-UZ,uz;q=0.9", "har 30 daqiqada"),
        ("", "ru-RU", "Данные сбрасываются"),
        ("?lang=xx", "de", "All data resets"),
    ],
)
async def test_language(client: Client, query: str, header: str, expected: str) -> None:
    page = await client.http.get(f"/{query}", headers={"Accept-Language": header})
    assert expected in page.text


async def test_headers_and_no_scripts(client: Client) -> None:
    page = await client.http.get("/")
    assert "script-src" not in page.headers["content-security-policy"]
    assert "default-src 'none'" in page.headers["content-security-policy"]
    assert page.headers["x-frame-options"] == "DENY"
    assert "<script" not in page.text


@pytest.mark.parametrize("path", ["/assets/landing.css", "/brand/logo.svg", "/brand/favicon.png"])
async def test_static_files(client: Client, path: str) -> None:
    response = await client.http.get(path)
    assert response.status_code == 200
    assert response.headers["x-content-type-options"] == "nosniff"
    assert "default-src 'none'" in response.headers["content-security-policy"]


async def test_package_source_is_not_served(client: Client) -> None:
    assert (await client.http.get("/assets/__init__.py")).status_code == 404
    assert (await client.http.get("/assets/../landing/__init__.py")).status_code == 404


async def test_admin_keeps_its_own_csp(client: Client) -> None:
    page = await client.http.get("/admin/")
    assert "script-src 'self'" in page.headers["content-security-policy"]
