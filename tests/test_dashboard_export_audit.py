"""Dashboard widgets, CSV/XLSX export and the audit log's redaction."""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from tests.conftest import Client, demo_password
from tests.factories import make_catalog


async def _login(client: Client, username: str) -> None:
    assert (await client.login(username, demo_password(username))).status_code == 200


async def test_every_widget_answers(
    client: Client, demo: dict[str, int], db: async_sessionmaker[AsyncSession]
) -> None:
    await make_catalog(db)
    await _login(client, "admin")
    widgets = (await client.get("/meta")).json()["dashboard"]
    assert len(widgets) == 9
    for widget in widgets:
        response = await client.get(f"/dashboard/{widget['id']}")
        assert response.status_code == 200, (widget, response.text)


async def test_seller_dashboard_is_scoped(
    client: Client, demo: dict[str, int], db: async_sessionmaker[AsyncSession]
) -> None:
    await make_catalog(db, owners=(demo["seller"], None))
    await _login(client, "seller")
    widgets = (await client.get("/meta")).json()["dashboard"]
    orders = next(w for w in widgets if w["title"] == "Orders")
    data = (await client.get(f"/dashboard/{orders['id']}")).json()
    assert data["value"] == 0  # the factory's orders have no lines of the seller's shop


async def test_viewer_exports_csv_and_xlsx(
    client: Client, demo: dict[str, int], db: async_sessionmaker[AsyncSession]
) -> None:
    await make_catalog(db)
    await _login(client, "viewer")
    csv = await client.get("/models/products/export", params={"format": "csv"})
    assert csv.status_code == 200, csv.text
    assert "SKU-0" in csv.text
    xlsx = await client.get("/models/orders/export", params={"format": "xlsx"})
    assert xlsx.status_code == 200, xlsx.text
    assert xlsx.content[:2] == b"PK"


async def test_customer_phone_and_email_are_redacted_in_audit(
    client: Client, demo: dict[str, int], db: async_sessionmaker[AsyncSession]
) -> None:
    catalog = await make_catalog(db)
    await _login(client, "admin")
    response = await client.send(
        "PATCH",
        f"/models/customers/items/{catalog.customer}",
        {"phone": "+998 99 123 45 67", "email": "new@example.test", "name": "Renamed"},
    )
    assert response.status_code == 200, response.text
    events = (await client.get("/models/faststudio_audit_event/items")).json()["items"]
    assert events, "the change is recorded"
    detail = await client.get(f"/models/faststudio_audit_event/items/{events[0]['pk']}")
    assert detail.status_code == 200
    assert "Renamed" in detail.text
    assert "[redacted]" in detail.text
    for secret in ("+998 99 123 45 67", "new@example.test", "c@example.test"):
        assert secret not in detail.text
        assert secret not in str(events)


async def test_exports_are_capped(client: Client, demo: dict[str, int]) -> None:
    await _login(client, "viewer")
    assert (await client.get("/meta")).json()["max_export_rows"] == 25_000


async def test_audit_log_hides_visitor_addresses_and_typed_usernames(
    client: Client, demo: dict[str, int]
) -> None:
    # A failed sign-in records the client address and what was typed as the
    # username (maybe a real e-mail); every visitor can sign in as admin.
    assert (await client.login("someone@real-mail.example", "wrong")).status_code == 401
    await _login(client, "admin")
    events = (await client.get("/models/faststudio_audit_event/items")).json()["items"]
    assert events
    for event in events:
        assert "client" not in event["data"]
        assert "submitted_username" not in event["data"]
        record = (await client.get(f"/models/faststudio_audit_event/items/{event['pk']}")).json()
        assert "client" not in record["data"]
        assert "submitted_username" not in record["data"]
        assert "real-mail" not in str(record)
