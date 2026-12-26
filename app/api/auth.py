"""Local password authentication, sessions, and account provisioning API."""

from __future__ import annotations

import secrets

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from starlette.responses import JSONResponse

from app.auth.dependencies import require_principal
from app.auth.models import AuthStatus, Principal, Role
from app.auth.store import (
    AuthStoreUnavailable,
    authenticate_user,
    change_password,
    count_users,
    create_organization_user,
    create_session,
    initialize_auth_store,
    invalidate_session,
    list_organization_users,
    provision_first_administrator,
)
from app.config import get_settings

REQUIRE_PRINCIPAL = Depends(require_principal)

router = APIRouter(prefix="/api/auth", tags=["authentication"])


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=8, max_length=256)


class BootstrapRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    bootstrap_token: str = Field(min_length=16, max_length=256)
    email: str = Field(min_length=3, max_length=254)
    display_name: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=12, max_length=256)
    organization_name: str = Field(default="Local Organization", min_length=1, max_length=160)


class CreateUserRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(min_length=3, max_length=254)
    display_name: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=12, max_length=256)
    role: Role


class ChangePasswordRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    password: str = Field(min_length=12, max_length=256)


@router.get("/status", response_model=AuthStatus)
def auth_status(request: Request) -> AuthStatus:
    principal = getattr(request.state, "principal", None)
    csrf_token = getattr(request.state, "csrf_token", None)
    if not isinstance(principal, Principal):
        return AuthStatus(authenticated=False)
    return AuthStatus(
        authenticated=True,
        user_id=principal.user_id,
        email=principal.email,
        display_name=principal.display_name,
        organization_id=principal.organization_id,
        organization_name=principal.organization_name,
        role=principal.role,
        csrf_token=csrf_token if isinstance(csrf_token, str) else None,
    )


@router.post("/login", response_model=AuthStatus)
def login(payload: LoginRequest, request: Request) -> JSONResponse:
    try:
        initialize_auth_store()
        forwarded = request.headers.get("x-forwarded-for")
        ip_address = (
            forwarded.split(",", 1)[0].strip()
            if forwarded
            else (request.client.host if request.client else "unknown")
        )
        user = authenticate_user(payload.email, payload.password, ip_address)
    except AuthStoreUnavailable as error:
        raise HTTPException(status_code=503, detail="Authentication unavailable.") from error
    except ValueError as error:
        raise HTTPException(status_code=429, detail=str(error)) from error
    if user is None:
        raise HTTPException(status_code=401, detail="Invalid email or password.")

    previous_session = request.cookies.get(get_settings().auth_cookie_name)
    if previous_session:
        invalidate_session(previous_session)
    raw_session, csrf_token, expires = create_session(user)
    principal = Principal(
        user_id=user.user_id,
        email=user.email,
        display_name=user.display_name,
        organization_id=user.organization_id,
        organization_name=user.organization_name,
        role=user.role,
    )
    response = AuthStatus(
        authenticated=True,
        user_id=principal.user_id,
        email=principal.email,
        display_name=principal.display_name,
        organization_id=principal.organization_id,
        organization_name=principal.organization_name,
        role=principal.role,
        csrf_token=csrf_token,
        password_change_required=user.password_change_required,
    )
    payload_response = JSONResponse(
        content=response.model_dump(mode="json"),
        status_code=200,
    )
    settings = get_settings()
    payload_response.set_cookie(
        settings.auth_cookie_name,
        raw_session,
        expires=expires,
        httponly=True,
        secure=settings.app_environment == "production",
        samesite="lax",
        path="/",
        max_age=settings.auth_session_minutes * 60,
    )
    payload_response.set_cookie(
        settings.auth_csrf_cookie_name,
        csrf_token,
        httponly=False,
        secure=settings.app_environment == "production",
        samesite="lax",
        path="/",
        max_age=settings.auth_session_minutes * 60,
    )
    return payload_response


@router.get("/users")
def list_users(
    principal: Principal = REQUIRE_PRINCIPAL,
) -> list[dict[str, object]]:
    try:
        users = list_organization_users(principal)
    except PermissionError as error:
        raise HTTPException(status_code=403, detail="Access denied.") from error
    return [
        {
            "user_id": user.user_id,
            "email": user.email,
            "display_name": user.display_name,
            "role": user.role.value,
            "active": user.active,
            "password_change_required": user.password_change_required,
        }
        for user in users
    ]


@router.post("/users")
def create_user(
    payload: CreateUserRequest,
    principal: Principal = REQUIRE_PRINCIPAL,
) -> dict[str, object]:
    try:
        user = create_organization_user(
            principal=principal,
            email=payload.email,
            display_name=payload.display_name,
            password=payload.password,
            role=payload.role,
        )
    except PermissionError as error:
        raise HTTPException(status_code=403, detail="Access denied.") from error
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    return {
        "user_id": user.user_id,
        "email": user.email,
        "display_name": user.display_name,
        "role": user.role.value,
        "password_change_required": True,
    }


@router.post("/change-password")
def change_password_endpoint(
    payload: ChangePasswordRequest,
    principal: Principal = REQUIRE_PRINCIPAL,
) -> dict[str, str]:
    try:
        change_password(principal.user_id, payload.password)
    except LookupError as error:
        raise HTTPException(status_code=404, detail="User not found.") from error
    return {"status": "password_changed"}


@router.post("/logout")
def logout(request: Request) -> JSONResponse:
    settings = get_settings()
    cookie = request.cookies.get(settings.auth_cookie_name)
    if cookie:
        from app.auth.store import invalidate_session

        invalidate_session(cookie)
    from starlette.responses import JSONResponse

    response = JSONResponse({"status": "logged_out"})
    response.delete_cookie(settings.auth_cookie_name, path="/")
    response.delete_cookie(settings.auth_csrf_cookie_name, path="/")
    return response


@router.post("/bootstrap", response_model=AuthStatus)
def bootstrap(payload: BootstrapRequest, request: Request) -> JSONResponse:
    settings = get_settings()
    configured = settings.auth_bootstrap_token
    if not configured or not secrets.compare_digest(payload.bootstrap_token, configured):
        raise HTTPException(status_code=403, detail="Invalid bootstrap token.")
    try:
        initialize_auth_store()
        if count_users() != 0:
            raise HTTPException(status_code=409, detail="Authentication is already provisioned.")
        user = provision_first_administrator(
            email=str(payload.email),
            display_name=payload.display_name,
            password=payload.password,
            organization_name=payload.organization_name,
        )
    except AuthStoreUnavailable as error:
        raise HTTPException(status_code=503, detail="Authentication unavailable.") from error
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error

    raw_session, csrf_token, expires = create_session(user)
    principal = Principal(
        user_id=user.user_id,
        email=user.email,
        display_name=user.display_name,
        organization_id=user.organization_id,
        organization_name=user.organization_name,
        role=user.role,
    )
    response = AuthStatus(
        authenticated=True,
        user_id=principal.user_id,
        email=principal.email,
        display_name=principal.display_name,
        organization_id=principal.organization_id,
        organization_name=principal.organization_name,
        role=principal.role,
        csrf_token=csrf_token,
    )
    payload_response = JSONResponse(response.model_dump(mode="json"), status_code=200)
    payload_response.set_cookie(
        settings.auth_cookie_name,
        raw_session,
        expires=expires,
        httponly=True,
        secure=settings.app_environment == "production",
        samesite="lax",
        path="/",
        max_age=settings.auth_session_minutes * 60,
    )
    payload_response.set_cookie(
        settings.auth_csrf_cookie_name,
        csrf_token,
        httponly=False,
        secure=settings.app_environment == "production",
        samesite="lax",
        path="/",
        max_age=settings.auth_session_minutes * 60,
    )
    return payload_response
