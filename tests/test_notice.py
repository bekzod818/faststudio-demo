"""The sign-in notice (FastStudio 1.1 ``login_notice``) and the host's own responses."""

from __future__ import annotations

import json
import re

import pytest

from silkroad.access import DEMO_ACCOUNTS
from silkroad.i18n import LOCALES
from silkroad.notice import login_notice
from tests.conftest import Client

_CONFIG = re.compile(r'<script type="application/json" id="fs-config">(.*?)</script>', re.S)


async def _config(client: Client) -> dict[str, object]:
    page = await client.http.get("/admin/")
    assert page.status_code == 200
    match = _CONFIG.search(page.text)
    assert match is not None
    config: dict[str, object] = json.loads(match.group(1))
    return config


async def test_sign_in_page_carries_the_notice_in_every_language(client: Client) -> None:
    notices = (await _config(client))["login_notice"]
    assert notices == login_notice(30)
    assert isinstance(notices, dict)
    assert set(notices) == set(LOCALES)


@pytest.mark.parametrize("locale", LOCALES)
def test_notice_lists_every_account_and_the_reset(locale: str) -> None:
    text = login_notice(30)[locale]
    for account in DEMO_ACCOUNTS:
        assert f"{account.username} / {account.password}" in text
    assert "30" in text
    assert len(text) <= 500  # FastStudio's limit (ADR-0031 §1)


def test_notice_follows_the_reset_interval() -> None:
    assert all("45" in text for text in login_notice(45).values())


async def test_home_redirects_to_the_admin(client: Client) -> None:
    response = await client.http.get("/")
    assert response.status_code == 302
    assert response.headers["location"] == "/admin/"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["content-security-policy"] == (
        "default-src 'none'; frame-ancestors 'none'"
    )


@pytest.mark.parametrize("path", ["/assets/landing.css", "/brand/logo.svg"])
async def test_no_other_host_files_are_served(client: Client, path: str) -> None:
    response = await client.http.get(path)
    assert response.status_code == 404
    assert response.headers["x-content-type-options"] == "nosniff"


async def test_admin_keeps_its_own_csp(client: Client) -> None:
    page = await client.http.get("/admin/")
    assert "script-src 'self'" in page.headers["content-security-policy"]
