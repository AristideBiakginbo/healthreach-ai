"""HTTP API and configuration tests."""

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import app


def test_health_endpoint_reports_application_liveness() -> None:
    with TestClient(app) as client:
        response = client.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "HealthReach AI"}


@pytest.mark.parametrize("route", ["/", "/workspace", "/status"])
def test_public_workspace_and_diagnostics_routes_return_pages(route: str) -> None:
    with TestClient(app) as client:
        response = client.get(route)

    assert response.status_code == 200


def test_settings_load_environment_values(monkeypatch) -> None:
    monkeypatch.setenv("APP_NAME", "Test HealthReach")
    monkeypatch.setenv("APP_ENVIRONMENT", "test")

    settings = Settings(_env_file=None)

    assert settings.app_name == "Test HealthReach"
    assert settings.app_environment == "test"
