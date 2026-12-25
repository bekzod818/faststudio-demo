"""Users, groups and permissions: visible to the Admin group, changeable by nobody.

Server-side defense in depth: the class options switch create, edit and
delete off, and the permission hooks refuse them again for every record.
"""

from __future__ import annotations

from typing import Any

from faststudio import ModelAdmin
from faststudio.contrib.auth import group_admin, permission_admin, user_admin
from starlette.requests import Request

from silkroad.db import auth

#: The shared demo accounts. They must never change (docs/safety.md).
DEMO_USERNAMES = frozenset({"admin", "seller", "viewer"})


class _ReadOnly(ModelAdmin):
    can_create = False
    can_edit = False
    can_delete = False

    @classmethod
    async def has_create_permission(cls, request: Request) -> bool:
        return False

    @classmethod
    async def has_edit_permission(cls, request: Request, obj: Any = None) -> bool:
        return False

    @classmethod
    async def has_delete_permission(cls, request: Request, obj: Any = None) -> bool:
        return False


class UserAdmin(_ReadOnly, user_admin(auth)):  # type: ignore[misc]
    pass


class GroupAdmin(_ReadOnly, group_admin(auth)):  # type: ignore[misc]
    pass


class PermissionAdmin(_ReadOnly, permission_admin(auth)):  # type: ignore[misc]
    pass


ACCOUNT_ADMINS: tuple[type[ModelAdmin], ...] = (UserAdmin, GroupAdmin, PermissionAdmin)
