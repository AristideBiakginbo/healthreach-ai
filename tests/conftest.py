"""Test fixtures for isolated authentication and existing application regressions."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient


@pytest.fixture(autouse=True)
def isolated_auth_store(
    tmp_path: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[None]:
    """Provision one real test identity in an isolated persistent SQLite store."""

    from app.auth.store import (
        count_users,
        initialize_auth_store,
        provision_first_administrator,
    )
    from app.config import get_settings

    monkeypatch.setenv("AUTH_DATABASE_PATH", str(tmp_path / "auth.sqlite3"))
    get_settings.cache_clear()
    initialize_auth_store()
    if count_users() == 0:
        provision_first_administrator(
            email="admin@example.test",
            display_name="Test Administrator",
            password="test-password-123",
        )

    original_request = TestClient.request
    initialized: dict[int, str | None] = {}

    def authenticated_request(
        client: TestClient,
        method: str,
        url: str,
        *args: Any,
        **kwargs: Any,
    ) -> Any:
        if url.startswith("/api/auth/login"):
            response = original_request(client, method, url, *args, **kwargs)
            if response.status_code == 200:
                csrf = response.json().get("csrf_token")
                initialized[id(client)] = (
                    csrf if isinstance(csrf, str) else None
                )
            return response

        if initialized.get(id(client)) is None:
            login = original_request(
                client,
                "POST",
                "/api/auth/login",
                json={
                    "email": "admin@example.test",
                    "password": "test-password-123",
                },
            )
            if login.status_code != 200:
                return login
            csrf = login.json().get("csrf_token")
            initialized[id(client)] = (
                csrf if isinstance(csrf, str) else None
            )

        headers = dict(kwargs.pop("headers", {}) or {})
        headers.setdefault("Origin", "http://testserver")
        if method.upper() in ("POST", "PUT", "PATCH", "DELETE"):
            csrf = initialized.get(id(client))
            if csrf:
                headers.setdefault("X-CSRF-Token", csrf)
        kwargs["headers"] = headers
        return original_request(client, method, url, *args, **kwargs)

    monkeypatch.setattr(TestClient, "request", authenticated_request)
    yield
    get_settings.cache_clear()
