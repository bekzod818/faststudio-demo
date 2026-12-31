"""One smoke path per demo account, plus the sign-in notice."""

from __future__ import annotations

import re

import pytest
from playwright.sync_api import Page, expect

from tests.e2e.conftest import BASE_URL, open_model, record_count, sign_in

pytestmark = pytest.mark.e2e
ALL_PRODUCTS = 2000


def test_sign_in_page_shows_the_demo_accounts(page: Page) -> None:
    page.goto(f"{BASE_URL}/")
    expect(page).to_have_url(f"{BASE_URL}/admin/")
    notice = page.get_by_text("Sign in with a demo account", exact=False)
    for username in ("admin", "seller", "viewer"):
        expect(notice).to_contain_text(f"{username} / silkroad-{username}")
    expect(notice).to_contain_text("resets every 30 minutes")
    expect(page.get_by_role("button", name="Sign in")).to_be_visible()


def test_admin_edits_catalog_but_not_accounts(page: Page) -> None:
    sign_in(page, "admin")
    expect(page.get_by_role("region", name="Orders", exact=True)).to_contain_text("20,000")
    open_model(page, "Products")
    assert record_count(page) == ALL_PRODUCTS
    expect(page.get_by_role("link", name="Add product")).to_be_visible()
    open_model(page, "Users")
    expect(page.get_by_role("main").get_by_role("link", name=re.compile("^Add "))).to_have_count(0)
    assert record_count(page) == 3
    expect(page.get_by_text("Protected account")).to_have_count(3)
    page.get_by_role("row", name=re.compile(" viewer ")).get_by_role("link").first.click()
    expect(page.get_by_text("Editing users is disabled.")).to_be_visible()


def test_seller_sees_only_its_shops(page: Page) -> None:
    sign_in(page, "seller")
    open_model(page, "Sellers")
    assert record_count(page) == 3
    open_model(page, "Products")
    assert 0 < record_count(page) < ALL_PRODUCTS
    expect(page.get_by_role("toolbar", name="Actions")).to_be_visible()
    expect(page.get_by_role("navigation", name="Models").get_by_text("Users")).to_have_count(0)


def test_viewer_reads_and_exports_only(page: Page) -> None:
    sign_in(page, "viewer")
    open_model(page, "Products")
    assert record_count(page) == ALL_PRODUCTS
    expect(page.get_by_role("link", name="Export CSV")).to_be_visible()
    expect(page.get_by_role("link", name="Add product")).to_have_count(0)
    expect(page.get_by_role("toolbar", name="Actions")).to_have_count(0)
    page.locator("main table tbody tr").first.get_by_role("link").first.click()
    expect(page.get_by_text("Editing products is disabled.")).to_be_visible()
