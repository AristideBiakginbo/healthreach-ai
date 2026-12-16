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


@pytest.mark.parametrize(
    "route",
    ["/", "/workspace", "/data", "/accessibility", "/status"],
)
def test_public_workspace_and_diagnostics_routes_return_pages(route: str) -> None:
    with TestClient(app) as client:
        response = client.get(route)

    assert response.status_code == 200


def test_data_api_returns_read_only_status_and_catalog() -> None:
    with TestClient(app) as client:
        status_response = client.get("/api/data/status")
        catalog_response = client.get("/api/data/catalog")
        study_area_response = client.get("/api/study-areas")

    assert status_response.status_code == 200
    assert status_response.json()["study_area_count"] >= 0
    assert catalog_response.status_code == 200
    assert isinstance(catalog_response.json(), list)
    assert study_area_response.status_code == 200
    assert isinstance(study_area_response.json(), list)


def test_accessibility_status_endpoint_validates_study_area() -> None:
    with TestClient(app) as client:
        response = client.get(
            "/api/accessibility/status",
            params={"study_area_id": "morocco-azilal"},
        )
    assert response.status_code == 200
    assert response.json()["study_area_id"] == "morocco-azilal"


def test_accessibility_api_rejects_invalid_study_area_and_threshold() -> None:
    with TestClient(app) as client:
        invalid_area = client.get(
            "/api/accessibility/status",
            params={"study_area_id": "../morocco"},
        )
        invalid_threshold = client.get(
            "/api/accessibility/summary",
            params={
                "study_area_id": "morocco-azilal",
                "thresholds": "15,0",
            },
        )
    assert invalid_area.status_code == 422
    assert invalid_threshold.status_code == 422


def test_settings_load_environment_values(monkeypatch) -> None:
    monkeypatch.setenv("APP_NAME", "Test HealthReach")
    monkeypatch.setenv("APP_ENVIRONMENT", "test")

    settings = Settings(_env_file=None)

    assert settings.app_name == "Test HealthReach"
    assert settings.app_environment == "test"
