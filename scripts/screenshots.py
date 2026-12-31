"""Regenerate the README screenshots from a running stack.

SILKROAD_E2E_URL=https://localhost:8443 uv run python scripts/screenshots.py
"""

from __future__ import annotations

import os
from pathlib import Path

from playwright.sync_api import Page, expect, sync_playwright

BASE = os.environ.get("SILKROAD_E2E_URL", "https://localhost:8443").rstrip("/")
OUT = Path(__file__).resolve().parents[1] / "docs" / "screenshots"


def sign_in(page: Page, username: str) -> None:
    page.goto(f"{BASE}/admin/")
    page.get_by_label("Username").fill(username)
    page.get_by_label("Password").fill(f"silkroad-{username}")
    page.get_by_role("button", name="Sign in").click()
    expect(page.get_by_role("heading", level=1)).not_to_have_text("Silk Road Market · demo")


def shot(page: Page, name: str, *, full_page: bool = False) -> None:
    page.wait_for_load_state("networkidle")
    page.screenshot(path=OUT / f"{name}.png", full_page=full_page)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for scheme in ("light", "dark"):
            page = browser.new_context(
                ignore_https_errors=True,
                viewport={"width": 1440, "height": 900},
                color_scheme=scheme,
                locale="en-US",
            ).new_page()
            if scheme == "light":
                page.goto(f"{BASE}/")  # redirects to the sign-in page and its notice
                expect(page.get_by_role("button", name="Sign in")).to_be_visible()
                shot(page, "sign-in")
            sign_in(page, "admin")
            shot(page, f"dashboard-{scheme}")
            if scheme == "dark":
                continue
            page.goto(f"{BASE}/admin/models/products")
            shot(page, "products")
            page.goto(f"{BASE}/admin/models/products/items/117")
            shot(page, "product-form")
            page.goto(f"{BASE}/admin/models/orders/items/1")
            shot(page, "order-items", full_page=True)
            page.goto(f"{BASE}/admin/models/products/items/117")
            page.get_by_role("combobox", name="Language").first.select_option("uz")
            shot(page, "product-form-uz")
        browser.close()


if __name__ == "__main__":
    main()
