"""HTTP API and configuration tests."""

import pytest
from fastapi.testclient import TestClient

from app.api import data as data_api
from app.config import Settings
from app.main import app
from app.ui.copy import WORKSPACE_NAVIGATION_GROUPS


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


def test_workspace_navigation_marks_only_overview_as_active() -> None:
    active_items = [
        label
        for _, items in WORKSPACE_NAVIGATION_GROUPS
        for label, _, is_active in items
        if is_active
    ]

    assert active_items == ["Overview"]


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


def test_accessibility_api_omitted_thresholds_defer_to_area_configuration(
    monkeypatch,
) -> None:
    calls: list[tuple[object, ...]] = []
    monkeypatch.setattr(
        data_api,
        "run_accessibility",
        lambda *args: calls.append(args) or {"coverage": []},
    )

    with TestClient(app) as client:
        response = client.get(
            "/api/accessibility/summary",
            params={"study_area_id": "test-area"},
        )

    assert response.status_code == 200
    assert calls[0][2] is None


def test_settings_load_environment_values(monkeypatch) -> None:
    monkeypatch.setenv("APP_NAME", "Test HealthReach")
    monkeypatch.setenv("APP_ENVIRONMENT", "test")

    settings = Settings(_env_file=None)

    assert settings.app_name == "Test HealthReach"
    assert settings.app_environment == "test"
