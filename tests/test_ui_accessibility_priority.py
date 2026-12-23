"""Focused tests for study-area selection and accessibility UI state."""

import json
import logging
import re
import time
from pathlib import Path
from threading import Event

import geopandas as gpd
from fastapi.testclient import TestClient
from nicegui import Client, ui
from shapely.geometry import Point

from app.config import Settings
from app.data_engineering.schemas import (
    DataClassification,
    DatasetCatalogRecord,
    DatasetStatus,
    ValidationStatus,
)
from app.domain.study_area import DataAvailability, StudyArea
from app.main import app
from app.ui import pages
from app.ui.study_area_selection import (
    select_default_study_area,
    study_area_classification_label,
)


def _area(
    study_area_id: str,
    availability: DataAvailability = DataAvailability.VALIDATED,
) -> StudyArea:
    return StudyArea(
        study_area_id=study_area_id,
        country_name="Test country",
        iso_country_code="GB",
        administrative_region=study_area_id,
        projected_crs="EPSG:32630",
        travel_mode="driving",
        accessibility_thresholds_minutes=(15, 30, 45, 60, 90, 120),
        data_availability=availability,
    )


def _record(
    study_area_id: str,
    classification: DataClassification,
) -> DatasetCatalogRecord:
    return DatasetCatalogRecord(
        dataset_id=f"{study_area_id}-boundary",
        study_area_id=study_area_id,
        dataset_name="Boundary",
        source_organization="Test source",
        classification=classification,
        availability_status=DatasetStatus.VALIDATED,
        validation_status=ValidationStatus.VALIDATED,
    )


def _snapshot(
    areas: tuple[StudyArea, ...],
    records: tuple[DatasetCatalogRecord, ...],
) -> pages.ReadinessSnapshot:
    return pages.ReadinessSnapshot(
        study_areas=areas,
        catalog_records=records,
        status=None,
    )


def _install_accessibility_page_fixtures(monkeypatch, tmp_path: Path) -> None:
    area = _area("real-pilot")
    records = (_record("real-pilot", DataClassification.REAL),)
    gpd.GeoDataFrame(
        {"facility_type": ["clinic"], "source_id": ["facility-1"]},
        geometry=[Point(-3.0, 52.0)],
        crs="EPSG:4326",
    ).to_file(tmp_path / "facilities.geojson", driver="GeoJSON")
    monkeypatch.setattr(
        pages,
        "_load_readiness_snapshot",
        lambda study_area_id=None: _snapshot((area,), records),
    )
    monkeypatch.setattr(pages, "study_area_directory", lambda _: tmp_path)
    monkeypatch.setattr(pages, "accessibility_outputs_are_current", lambda *_: True)
    monkeypatch.setattr(
        pages,
        "get_settings",
        lambda: Settings(preferred_real_pilot_study_area_id="real-pilot"),
    )


def _open_accessibility_page(client: TestClient):
    response = client.get("/accessibility")
    assert response.status_code == 200
    match = re.search(r"'client_id': '([0-9a-f-]+)'", response.text)
    assert match is not None
    page_client = Client.instances[match.group(1)]
    run_button = next(
        element
        for element in page_client.elements.values()
        if isinstance(element, ui.button) and element.text == "Run analysis"
    )
    return page_client, run_button


def _click_accessibility_run_button(page_client, run_button) -> None:
    click_listener = next(
        listener for listener in run_button._event_listeners.values() if listener.type == "click"
    )
    page_client.handle_event(
        {
            "id": run_button.id,
            "listener_id": click_listener.id,
            "args": [],
        }
    )


def _wait_for_label(page_client, text: str, timeout: float = 3.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if any(
            isinstance(element, ui.label) and text in element.text
            for element in page_client.elements.values()
        ):
            return True
        time.sleep(0.01)
    return False


def test_default_selection_prefers_configured_real_pilot_and_classifies_fallback() -> None:
    real_pilot = _area("real-pilot")
    synthetic_area = _area("synthetic-demo", DataAvailability.DATA_AVAILABLE)
    areas = (synthetic_area, real_pilot)
    records = (
        _record("synthetic-demo", DataClassification.SYNTHETIC),
        _record("real-pilot", DataClassification.REAL),
    )

    selected = select_default_study_area(areas, records, "real-pilot")
    synthetic_preference = select_default_study_area(
        areas,
        records,
        "synthetic-demo",
    )
    fallback = select_default_study_area(
        (synthetic_area, _area("unavailable", DataAvailability.UNAVAILABLE)),
        records,
        "unavailable",
    )

    assert selected == real_pilot
    assert synthetic_preference == real_pilot
    assert fallback == synthetic_area
    assert study_area_classification_label("synthetic-demo", records) == "Synthetic demonstration"
    assert study_area_classification_label("real-pilot", records) == "Real data"


def test_default_selection_fallback_is_deterministic_and_excludes_unavailable() -> None:
    areas = (
        _area("z-real"),
        _area("a-real"),
        _area("unavailable", DataAvailability.UNAVAILABLE),
    )
    records = (
        _record("z-real", DataClassification.REAL),
        _record("a-real", DataClassification.REAL),
        _record("unavailable", DataClassification.REAL),
    )

    selected = select_default_study_area(areas, records)

    assert selected is not None
    assert selected.study_area_id == "a-real"
    assert select_default_study_area((), ()) is None
    assert select_default_study_area((_area("unvalidated"),), ()) is None


def test_preferred_real_pilot_setting_is_environment_configurable(
    monkeypatch,
) -> None:
    monkeypatch.setenv(
        "PREFERRED_REAL_PILOT_STUDY_AREA_ID",
        "configured-pilot",
    )

    settings = Settings(_env_file=None)

    assert settings.preferred_real_pilot_study_area_id == "configured-pilot"


def test_priority_page_preserves_explicit_study_area_and_threshold(
    monkeypatch,
) -> None:
    areas = (_area("real-pilot"), _area("synthetic-demo", DataAvailability.DATA_AVAILABLE))
    records = (
        _record("real-pilot", DataClassification.REAL),
        _record("synthetic-demo", DataClassification.SYNTHETIC),
    )
    monkeypatch.setattr(
        pages,
        "_load_readiness_snapshot",
        lambda study_area_id=None: _snapshot(areas, records),
    )
    selected_ids: list[str] = []
    monkeypatch.setattr(
        pages,
        "get_equity_status",
        lambda study_area_id: (
            selected_ids.append(study_area_id)
            or {"status": "not_ready", "reason": "Persisted results unavailable."}
        ),
    )
    monkeypatch.setattr(
        pages,
        "get_settings",
        lambda: Settings(preferred_real_pilot_study_area_id="real-pilot"),
    )

    with TestClient(app) as client:
        response = client.get(
            "/priority",
            params={
                "study_area_id": "synthetic-demo",
                "threshold_minutes": 45,
            },
        )
        default_response = client.get("/priority")

    assert response.status_code == 200
    assert default_response.status_code == 200
    assert selected_ids == ["synthetic-demo", "real-pilot"]
    assert "Study area · synthetic-demo · Synthetic demonstration" in response.text
    assert "45 minutes" in response.text
    assert "Study area · real-pilot · Real data" in default_response.text


def test_priority_page_handles_invalid_and_unavailable_study_areas(
    monkeypatch,
) -> None:
    areas = (
        _area("available"),
        _area("offline", DataAvailability.UNAVAILABLE),
    )
    records = (
        _record("available", DataClassification.REAL),
        _record("offline", DataClassification.SYNTHETIC),
    )
    monkeypatch.setattr(
        pages,
        "_load_readiness_snapshot",
        lambda study_area_id=None: _snapshot(areas, records),
    )
    status_calls: list[str] = []
    monkeypatch.setattr(
        pages,
        "get_equity_status",
        lambda study_area_id: (
            status_calls.append(study_area_id)
            or {"status": "not_ready", "reason": "Persisted results unavailable."}
        ),
    )

    with TestClient(app) as client:
        invalid = client.get("/priority", params={"study_area_id": "unknown"})
        unavailable = client.get("/priority", params={"study_area_id": "offline"})

    assert "Requested study area is not configured." in invalid.text
    assert "Selected study area is unavailable." in unavailable.text
    assert "Synthetic demonstration" in unavailable.text
    assert status_calls == []


def test_accessibility_kpis_follow_persisted_threshold_and_facility_parameters(
    tmp_path: Path,
    monkeypatch,
) -> None:
    area = _area("real-pilot").model_copy(
        update={
            "accessibility_thresholds_minutes": (45, 60),
            "accessibility_facility_categories": ("clinic",),
        }
    )
    records = (_record("real-pilot", DataClassification.REAL),)
    monkeypatch.setattr(
        pages,
        "_load_readiness_snapshot",
        lambda study_area_id=None: _snapshot((area,), records),
    )
    monkeypatch.setattr(pages, "study_area_directory", lambda _: tmp_path)
    monkeypatch.setattr(pages, "accessibility_outputs_are_current", lambda *_: True)
    gpd.GeoDataFrame(
        {"facility_type": ["clinic"], "source_id": ["facility-1"]},
        geometry=[Point(-3.0, 52.0)],
        crs="EPSG:4326",
    ).to_file(tmp_path / "facilities.geojson", driver="GeoJSON")
    analysis_id = "persisted-analysis"
    (tmp_path / "accessibility-analysis.json").write_text(
        json.dumps(
            {
                "analysis_id": analysis_id,
                "study_area_id": "real-pilot",
                "parameters": {
                    "threshold_minutes": [45],
                    "facility_types": ["clinic"],
                },
            }
        ),
        encoding="utf-8",
    )
    (tmp_path / "accessibility-summary.json").write_text(
        json.dumps(
            {
                "analysis_id": analysis_id,
                "total_valid_population": 100,
                "selected_mapped_facility_count": 2,
                "coverage": [
                    {
                        "threshold_min": 30,
                        "coverage_percent": 12.5,
                        "weighted_mean_travel_time_s": 1800,
                    },
                    {
                        "threshold_min": 45,
                        "coverage_percent": 88.8,
                        "weighted_mean_travel_time_s": 2700,
                    },
                ],
            }
        ),
        encoding="utf-8",
    )
    analysis_calls: list[str] = []
    monkeypatch.setattr(
        pages,
        "run_accessibility",
        lambda *args: analysis_calls.append("called"),
    )

    with TestClient(app) as client:
        response = client.get("/accessibility")

    assert response.status_code == 200
    assert "Persisted analysis parameters: 45 minutes · clinic." in response.text
    assert "Threshold options: 45, 60 minutes (study area metadata)." in response.text
    assert (
        "An empty facility selection includes the study area's configured categories."
        in response.text
    )
    assert "45-minute coverage" in response.text
    assert "88.8%" in response.text
    assert "Mean travel time (45-minute threshold)" in response.text
    assert "30-minute coverage" not in response.text
    assert "Study-area boundary geometry is missing." in response.text
    assert analysis_calls == []


def test_accessibility_parameter_changes_are_detected_as_unapplied() -> None:
    persisted = pages.PersistedAccessibilityAnalysis(
        summary={},
        thresholds=(45,),
        facility_types=("clinic",),
    )

    assert pages._persisted_parameters_match(persisted, 45, ("clinic",))
    assert not pages._persisted_parameters_match(persisted, 30, ("clinic",))
    assert not pages._persisted_parameters_match(persisted, 45, ("hospital",))


def test_accessibility_map_adds_boundary_and_keeps_facility_markers() -> None:
    class FakeMap:
        def __init__(self) -> None:
            self.layers: list[tuple[str, list[object]]] = []
            self.markers: list[tuple[float, float]] = []

        def generic_layer(self, *, name: str, args: list[object]) -> None:
            self.layers.append((name, args))

        def marker(self, *, latlng: tuple[float, float]) -> None:
            self.markers.append(latlng)

    map_widget = FakeMap()
    boundary = {"type": "FeatureCollection", "features": []}
    facilities = gpd.GeoDataFrame(
        {"facility_type": ["clinic"]},
        geometry=[Point(-7.0, 32.0)],
        crs="EPSG:4326",
    )

    pages._add_accessibility_map_layers(
        map_widget,
        boundary,
        facilities,
    )

    assert map_widget.layers[0][0] == "geoJSON"
    assert map_widget.layers[0][1][1]["style"]["color"] == "#134E4A"
    assert map_widget.markers == [(32.0, -7.0)]


def test_accessibility_map_handles_missing_and_unreadable_boundary(
    tmp_path: Path,
) -> None:
    boundary, facilities, center, notice = pages._load_accessibility_map_data(tmp_path)

    assert boundary is None
    assert facilities is None
    assert center is None
    assert notice == "Study-area boundary geometry is missing."

    (tmp_path / "administrative.geojson").write_text("{invalid", encoding="utf-8")
    boundary, facilities, center, notice = pages._load_accessibility_map_data(tmp_path)

    assert boundary is None
    assert facilities is None
    assert center is None
    assert notice == "Study-area boundary geometry could not be loaded."


def test_accessibility_run_uses_selected_parameters_prevents_duplicates_and_refreshes(
    tmp_path: Path,
    monkeypatch,
) -> None:
    _install_accessibility_page_fixtures(monkeypatch, tmp_path)
    service_started = Event()
    release_service = Event()
    reload_calls: list[bool] = []
    monkeypatch.setattr(
        pages.ui.navigate,
        "reload",
        lambda: reload_calls.append(True),
    )
    calls: list[tuple[str, str, tuple[int, ...], tuple[str, ...]]] = []
    summary = {
        "analysis_id": "mock-analysis",
        "total_valid_population": 120,
        "selected_mapped_facility_count": 2,
        "coverage": [
            {
                "threshold_min": 45,
                "coverage_percent": 77.5,
                "weighted_mean_travel_time_s": 2700,
            }
        ],
    }

    def mock_run_accessibility(
        study_area_id: str,
        directory: str,
        thresholds: tuple[int, ...],
        facility_types: tuple[str, ...],
    ) -> dict[str, object]:
        calls.append((study_area_id, directory, thresholds, facility_types))
        service_started.set()
        if not release_service.wait(timeout=5):
            raise RuntimeError("Timed out waiting for the test to release the mock.")
        (Path(directory) / "accessibility-analysis.json").write_text(
            json.dumps(
                {
                    "analysis_id": "mock-analysis",
                    "study_area_id": study_area_id,
                    "parameters": {
                        "threshold_minutes": list(thresholds),
                        "facility_types": list(facility_types),
                    },
                }
            ),
            encoding="utf-8",
        )
        return summary

    monkeypatch.setattr(pages, "run_accessibility", mock_run_accessibility)

    with TestClient(app) as client:
        page_client, run_button = _open_accessibility_page(client)
        selectors = [
            element for element in page_client.elements.values() if isinstance(element, ui.select)
        ]
        threshold_select = next(
            element for element in selectors if element.label == "Coverage threshold (minutes)"
        )
        facility_filter = next(
            element for element in selectors if element.label == "Facility types"
        )
        threshold_select.value = 45
        facility_filter.value = ["clinic"]
        assert calls == []

        try:
            _click_accessibility_run_button(page_client, run_button)
            assert service_started.wait(timeout=3)
            assert _wait_for_label(
                page_client,
                "Running accessibility analysis. This may take a few minutes.",
            )
            assert run_button.text == "Running analysis…"
            assert not run_button.enabled

            _click_accessibility_run_button(page_client, run_button)
            assert calls == [("real-pilot", str(tmp_path), (45,), ("clinic",))]
        finally:
            release_service.set()

        summary_path = tmp_path / "accessibility-summary.json"
        deadline = time.monotonic() + 5
        while not summary_path.is_file() and time.monotonic() < deadline:
            time.sleep(0.01)
        assert summary_path.is_file()
        assert _wait_for_label(
            page_client,
            "Analysis complete. Refreshing persisted results.",
        )
        assert reload_calls == [True]
        refreshed = client.get("/accessibility")

    assert "Persisted analysis parameters: 45 minutes · clinic." in refreshed.text
    assert "77.5%" in refreshed.text
    assert "45-minute coverage" in refreshed.text


def test_accessibility_run_validation_errors_are_visible(
    tmp_path: Path,
    monkeypatch,
) -> None:
    _install_accessibility_page_fixtures(monkeypatch, tmp_path)
    analysis_calls: list[bool] = []
    monkeypatch.setattr(
        pages,
        "run_accessibility",
        lambda *args: analysis_calls.append(True),
    )

    with TestClient(app) as client:
        page_client, run_button = _open_accessibility_page(client)
        threshold_select = next(
            element
            for element in page_client.elements.values()
            if isinstance(element, ui.select) and element.label == "Coverage threshold (minutes)"
        )
        threshold_select.value = "invalid"
        _click_accessibility_run_button(page_client, run_button)

        assert _wait_for_label(
            page_client,
            "Select an available travel-time threshold before running analysis.",
        )
        assert analysis_calls == []
        assert run_button.enabled


def test_accessibility_run_execution_failures_are_visible_and_reenable_button(
    tmp_path: Path,
    monkeypatch,
    caplog,
) -> None:
    _install_accessibility_page_fixtures(monkeypatch, tmp_path)

    def fail_run_accessibility(*args) -> None:
        raise OSError("private path detail")

    monkeypatch.setattr(pages, "run_accessibility", fail_run_accessibility)

    with caplog.at_level(logging.ERROR, logger="app.ui.pages"):
        with TestClient(app) as client:
            page_client, run_button = _open_accessibility_page(client)
            _click_accessibility_run_button(page_client, run_button)

            assert _wait_for_label(
                page_client,
                "Analysis failed. Verify the study-area datasets are complete "
                "and readable, then retry.",
            )
            assert run_button.enabled
            assert run_button.text == "Run analysis"
            assert not (tmp_path / "accessibility-summary.json").exists()
            assert all(
                not isinstance(element, ui.label) or "private path detail" not in element.text
                for element in page_client.elements.values()
            )

    assert "stage=service execution" in caplog.text
    assert "study_area_id=real-pilot" in caplog.text
    assert "threshold_minutes=30" in caplog.text
    assert "facility_types=all" in caplog.text
    assert "OSError: private path detail" in caplog.text
    assert "Traceback (most recent call last)" in caplog.text


def test_accessibility_summary_persistence_failures_log_stage_without_leaking_details(
    tmp_path: Path,
    monkeypatch,
    caplog,
) -> None:
    _install_accessibility_page_fixtures(monkeypatch, tmp_path)
    monkeypatch.setattr(pages, "run_accessibility", lambda *args: {"analysis_id": "mock"})
    original_write_text = Path.write_text

    def fail_summary_write(path: Path, data: str, *args, **kwargs):
        if path == tmp_path / "accessibility-summary.json":
            raise OSError("private path detail")
        return original_write_text(path, data, *args, **kwargs)

    monkeypatch.setattr(Path, "write_text", fail_summary_write)

    with caplog.at_level(logging.ERROR, logger="app.ui.pages"):
        with TestClient(app) as client:
            page_client, run_button = _open_accessibility_page(client)
            _click_accessibility_run_button(page_client, run_button)

            assert _wait_for_label(
                page_client,
                "Analysis failed. Verify the study-area datasets are complete "
                "and readable, then retry.",
            )
            assert run_button.enabled
            assert all(
                not isinstance(element, ui.label) or "private path detail" not in element.text
                for element in page_client.elements.values()
            )

    assert "stage=summary persistence" in caplog.text
    assert "OSError: private path detail" in caplog.text
