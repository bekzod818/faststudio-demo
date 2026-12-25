"""Theming: logo, dark logo and favicon served from the public branding route."""

from __future__ import annotations

from tests.conftest import Client


async def test_branding_is_served(client: Client) -> None:
    page = await client.http.get("/admin/")
    assert 'rel="icon"' in page.text
    assert "/admin/branding/" in page.text
    config = page.text.split('type="application/json"', 1)[1]
    assert "logo_url" in config


async def test_theme_css_and_logo(client: Client) -> None:
    page = (await client.http.get("/admin/")).text
    links = [part.split('"', 1)[0] for part in page.split('href="')[1:]]
    branding = [link for link in links if "branding/" in link]
    assert branding
    for link in branding:
        url = link if link.startswith("/") else f"/admin/{link}"
        response = await client.http.get(url)
        assert response.status_code == 200, url
        assert response.headers["x-content-type-options"] == "nosniff"
