"""Groups, their permissions and the three shared demo accounts.

Nobody is a superuser and nobody holds every permission (``ALL``): the
broadest demo account is the "Admin" group, which still cannot change
users, groups or permissions (they are read-only for everyone).
"""

from __future__ import annotations

from collections.abc import Collection, Iterable
from dataclasses import dataclass

from faststudio import hash_password
from faststudio.contrib.auth.models import PermissionMixin
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from silkroad.db import auth

#: Every model of the marketplace (not users, groups, permissions or audit).
DOMAIN = (
    "regions",
    "cities",
    "sellers",
    "categories",
    "tags",
    "products",
    "product_images",
    "promotions",
    "customers",
    "addresses",
    "orders",
    "order_items",
    "reviews",
)


def _view(*identities: str) -> set[str]:
    return {f"{identity}.view" for identity in identities}


def _perms(identity: str, *actions: str) -> set[str]:
    return {f"{identity}.{action}" for action in actions}


SELLER = (
    _view(*DOMAIN)
    | _perms("products", "create", "edit", "publish", "discount", "export")
    | _perms("product_images", "create", "edit", "delete")
    | _perms("sellers", "edit")
    | _perms("orders", "export")
)
OPERATOR = (
    _view(*DOMAIN)
    | _perms("sellers", "see_all")
    | _perms("orders", "edit", "ship", "export")
    | _perms("order_items", "create", "edit", "delete")
    | _perms("customers", "create", "edit", "export")
    | _perms("addresses", "create", "edit")
    | _perms("reviews", "delete")
)
VIEWER = (
    _view(*DOMAIN)
    | _perms("sellers", "see_all")
    | {f"{identity}.export" for identity in ("products", "orders", "customers", "reviews")}
)


@dataclass(frozen=True)
class DemoAccount:
    username: str
    password: str
    group: str
    email: str


#: Public on purpose: shown on the landing page. These accounts are read-only
#: for every visitor and the data resets every 30 minutes (docs/safety.md).
DEMO_ACCOUNTS = (
    DemoAccount("admin", "silkroad-admin", "Admin", "admin@demo.silkroad.test"),
    DemoAccount("seller", "silkroad-seller", "Seller", "seller@demo.silkroad.test"),
    DemoAccount("viewer", "silkroad-viewer", "Viewer", "viewer@demo.silkroad.test"),
)


def group_codenames(group: str, every: Collection[str]) -> set[str]:
    """The codenames a group gets, out of every codename that exists."""
    if group == "Admin":
        return set(every)
    wanted = {"Seller": SELLER, "Operator": OPERATOR, "Viewer": VIEWER}[group]
    missing = wanted - set(every)
    if missing:
        raise LookupError(f"unknown permissions for {group}: {sorted(missing)}")
    return wanted


async def _permissions(session: AsyncSession) -> dict[str, PermissionMixin]:
    rows = await session.scalars(select(auth.permission))
    return {row.codename: row for row in rows}


async def bootstrap_access(
    session_maker: async_sessionmaker[AsyncSession],
    *,
    accounts: Iterable[DemoAccount] = DEMO_ACCOUNTS,
) -> dict[str, int]:
    """Create the four groups and the demo accounts; return user ids by username.

    The permission rows must exist already (FastStudio creates them on the
    first admin request, see ``sync_permissions_on_startup``).
    """
    async with session_maker() as session, session.begin():
        permissions = await _permissions(session)
        if not permissions:
            raise LookupError("no permission rows: make one admin request first")
        groups = {}
        for name in ("Admin", "Seller", "Operator", "Viewer"):
            group = auth.group(name=name)
            codenames = group_codenames(name, permissions)
            group.permissions = [permissions[c] for c in sorted(codenames)]
            session.add(group)
            groups[name] = group
        users = {}
        for account in accounts:
            user = auth.user(
                username=account.username,
                email=account.email,
                password_hash=hash_password(account.password),
                is_active=True,
                is_superuser=False,
            )
            user.groups = [groups[account.group]]
            session.add(user)
            users[account.username] = user
        await session.flush()
        return {name: int(user.id) for name, user in users.items()}
