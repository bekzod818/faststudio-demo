"""Browser smoke tests against a running stack (docker compose up).

Run: SILKROAD_E2E_URL=https://localhost:8443 uv run pytest -m e2e
They are deselected from the default run, which has no browser or stack.
"""

from __future__ import annotations

import os
from typing import Any

import pytest
from playwright.sync_api import Page, expect

BASE_URL = os.environ.get("SILKROAD_E2E_URL", "https://localhost:8443").rstrip("/")


@pytest.fixture(scope="session")
def browser_context_args(browser_context_args: dict[str, Any]) -> dict[str, Any]:
    # Caddy's local CA signs https://localhost; a real domain has a public cert.
    return {**browser_context_args, "ignore_https_errors": True, "locale": "en-US"}


def sign_in(page: Page, username: str) -> None:
    page.goto(f"{BASE_URL}/admin/")
    page.get_by_label("Username").fill(username)
    page.get_by_label("Password").fill(f"silkroad-{username}")
    page.get_by_role("button", name="Sign in").click()
    expect(page.get_by_role("heading", name="Dashboard", level=1)).to_be_visible()


def open_model(page: Page, label: str) -> None:
    nav = page.get_by_role("navigation", name="Models")
    nav.get_by_role("link", name=label, exact=True).click()
    expect(page.get_by_role("heading", name=label, exact=True, level=1)).to_be_visible()


def record_count(page: Page) -> int:
    text = page.get_by_text(" records", exact=False).first.inner_text()
    return int(text.split()[0].replace(",", ""))
