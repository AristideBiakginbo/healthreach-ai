"""FastAPI and middleware authentication dependencies."""

from __future__ import annotations

from collections.abc import Callable

from fastapi import HTTPException, Request

from app.auth.models import Permission, Principal, Role
from app.auth.store import can_access_study_area


def require_principal(request: Request) -> Principal:
    principal = getattr(request.state, "principal", None)
    if not isinstance(principal, Principal):
        raise HTTPException(status_code=401, detail="Authentication required.")
    return principal


def require_permission(permission: Permission) -> Callable[[Request], Principal]:
    def dependency(request: Request) -> Principal:
        principal = require_principal(request)
        if not principal.has_permission(permission):
            raise HTTPException(status_code=403, detail="Access denied.")
        return principal

    return dependency


def require_study_area(principal: Principal, study_area_id: str) -> None:
    if not can_access_study_area(principal, study_area_id):
        raise HTTPException(status_code=403, detail="Study area access denied.")


def require_role(principal: Principal, *roles: Role) -> None:
    if principal.role not in roles:
        raise HTTPException(status_code=403, detail="Access denied.")
