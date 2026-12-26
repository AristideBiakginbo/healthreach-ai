"""Authentication, session, CSRF, and organization-isolation regressions."""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient

from app.agent.registry import dispatch_agent_tool
from app.auth.models import Principal, Role
from app.auth.store import (
    authenticate_user,
    can_access_study_area,
    create_agent_session,
    create_session,
    database_path,
    get_session,
    hash_password,
    initialize_auth_store,
    validate_csrf,
)
from app.main import app


def _login(client: TestClient) -> tuple[str, str]:
    response = client.post(
        "/api/auth/login",
        json={"email": "admin@example.test", "password": "test-password-123"},
        headers={"Origin": "http://testserver"},
    )
    assert response.status_code == 200
    body = response.json()
    return str(body["csrf_token"]), str(client.cookies["healthreach_session"])


def test_login_logout_csrf_and_cookie_security() -> None:
    with TestClient(app) as client:
        evil_origin = client.post(
            "/api/auth/login",
            json={"email": "admin@example.test", "password": "test-password-123"},
            headers={"Origin": "https://evil.example"},
        )
        assert evil_origin.status_code == 403
        csrf, _session = _login(client)
        assert csrf
        assert validate_csrf(_session, csrf)

        denied = client.post(
            "/api/auth/logout",
            headers={
                "Origin": "http://testserver",
                "X-CSRF-Token": "invalid",
            },
        )
        assert denied.status_code == 403

        logged_out = client.post(
            "/api/auth/logout",
            headers={
                "Origin": "http://testserver",
                "X-CSRF-Token": csrf,
            },
        )
        assert logged_out.status_code == 200, logged_out.text
        assert "healthreach_session" not in client.cookies


def test_session_rotation_and_expiration() -> None:
    with TestClient(app) as client:
        _csrf, first_session = _login(client)
        _csrf, second_session = _login(client)

    assert first_session != second_session
    assert get_session(first_session) is None
    assert get_session(second_session) is not None

    raw_session, _csrf, _expires = create_session(
        provision_user := (
            __import__(
                "app.auth.store",
                fromlist=["get_first_user"],
            ).get_first_user()
        )
    )
    with sqlite3.connect(database_path()) as connection:
        connection.execute(
            "UPDATE sessions SET expires_at=? WHERE session_hash=?",
            (
                (datetime.now(UTC) - timedelta(minutes=1)).isoformat(),
                __import__(
                    "app.auth.store",
                    fromlist=["_digest"],
                )._digest(raw_session),
            ),
        )
    assert get_session(raw_session) is None


def test_password_is_argon2id_and_not_plaintext() -> None:
    initialize_auth_store()
    password_hash = hash_password("long-test-password")
    assert password_hash.startswith("$argon2id$")
    assert "long-test-password" not in password_hash
    assert authenticate_user(
        "admin@example.test",
        "test-password-123",
        "127.0.0.1",
    ) is not None


def test_cross_organization_study_area_isolation() -> None:
    principal_a = Principal(
        user_id="usr-a",
        email="a@example.test",
        display_name="Organization A",
        organization_id="org-a",
        organization_name="Organization A",
        role=Role.HEALTH_ANALYST,
    )
    principal_b = Principal(
        user_id="usr-b",
        email="b@example.test",
        display_name="Organization B",
        organization_id="org-b",
        organization_name="Organization B",
        role=Role.VIEWER,
    )
    with sqlite3.connect(database_path()) as connection:
        now = datetime.now(UTC).isoformat()
        connection.execute(
            "INSERT OR IGNORE INTO organizations(organization_id,name,slug,created_at) "
            "VALUES(?,?,?,?)",
            ("org-a", "Organization A", "org-a", now),
        )
        connection.execute(
            "INSERT OR IGNORE INTO organizations(organization_id,name,slug,created_at) "
            "VALUES(?,?,?,?)",
            ("org-b", "Organization B", "org-b", now),
        )
        connection.execute(
            "INSERT OR IGNORE INTO study_area_access("
            "organization_id,study_area_id,granted_at) VALUES(?,?,?)",
            ("org-a", "private-area", now),
        )

    assert can_access_study_area(principal_a, "private-area") is True
    assert can_access_study_area(principal_b, "private-area") is False


def test_agent_session_owner_and_unauthorized_tool_enforcement() -> None:
    with sqlite3.connect(database_path()) as connection:
        row = connection.execute(
            "SELECT u.user_id,m.organization_id,o.name,m.role,u.email,u.display_name "
            "FROM users u "
            "JOIN organization_memberships m ON m.user_id=u.user_id "
            "JOIN organizations o ON o.organization_id=m.organization_id "
            "LIMIT 1"
        ).fetchone()
    assert row is not None
    principal_a = Principal(
        user_id=row[0],
        email=row[4],
        display_name=row[5],
        organization_id=row[1],
        organization_name=row[2],
        role=Role(row[3]),
    )
    principal_b = Principal(
        user_id="usr-other",
        email="other@example.test",
        display_name="Other",
        organization_id="org-other",
        organization_name="Other Org",
        role=Role.VIEWER,
    )
    session_id = create_agent_session(principal_a)
    assert session_id

    try:
        dispatch_agent_tool(
            "get_study_area_details",
            principal=principal_b,
            study_area_id="morocco-azilal",
        )
    except PermissionError:
        pass
    else:
        raise AssertionError("Cross-organization agent tool access was not rejected.")
