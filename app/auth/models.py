"""Typed authentication and RBAC contracts."""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, ConfigDict


class Role(StrEnum):
    PLATFORM_ADMIN = "platform_admin"
    ORGANIZATION_ADMIN = "organization_admin"
    HEALTH_ANALYST = "health_analyst"
    VIEWER = "viewer"


class Permission(StrEnum):
    READ_DATA = "read:data"
    READ_PRIVATE_DATA = "read:private_data"
    MANAGE_DATA = "manage:data"
    RUN_ANALYSIS = "run:analysis"
    RUN_PLANNING = "run:planning"
    USE_AGENT = "use:agent"
    MANAGE_USERS = "manage:users"
    MANAGE_PLATFORM = "manage:platform"


ROLE_PERMISSIONS: dict[Role, frozenset[Permission]] = {
    Role.PLATFORM_ADMIN: frozenset(Permission),
    Role.ORGANIZATION_ADMIN: frozenset(
        {
            Permission.READ_DATA,
            Permission.READ_PRIVATE_DATA,
            Permission.MANAGE_DATA,
            Permission.RUN_ANALYSIS,
            Permission.RUN_PLANNING,
            Permission.USE_AGENT,
            Permission.MANAGE_USERS,
        }
    ),
    Role.HEALTH_ANALYST: frozenset(
        {
            Permission.READ_DATA,
            Permission.READ_PRIVATE_DATA,
            Permission.RUN_ANALYSIS,
            Permission.RUN_PLANNING,
            Permission.USE_AGENT,
        }
    ),
    Role.VIEWER: frozenset(
        {
            Permission.READ_DATA,
            Permission.READ_PRIVATE_DATA,
            Permission.USE_AGENT,
        }
    ),
}


class Principal(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    user_id: str
    email: str
    display_name: str
    organization_id: str
    organization_name: str
    role: Role

    def has_permission(self, permission: Permission) -> bool:
        return permission in ROLE_PERMISSIONS[self.role]


class AuthStatus(BaseModel):
    model_config = ConfigDict(extra="forbid")

    authenticated: bool
    user_id: str | None = None
    email: str | None = None
    display_name: str | None = None
    organization_id: str | None = None
    organization_name: str | None = None
    role: Role | None = None
    csrf_token: str | None = None
    password_change_required: bool = False
