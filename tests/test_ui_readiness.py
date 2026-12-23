"""Catalog-backed availability copy for the landing, overview, and diagnostics pages."""

from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient

from app.api import data as data_api
from app.data_engineering import storage
from app.data_engineering.schemas import (
    DataClassification,
    DatasetCatalogRecord,
    DatasetStatus,
    ValidationStatus,
)
from app.domain.study_area import DataAvailability, StudyArea
from app.main import app
from app.ui import pages


def _study_area(
    study_area_id: str,
    region: str,
    availability: DataAvailability,
) -> StudyArea:
    return StudyArea(
        study_area_id=study_area_id,
        country_name="Test country",
        iso_country_code="GB",
        administrative_region=region,
        data_availability=availability,
    )


def _dataset(
    dataset_id: str,
    study_area_id: str,
    classification: DataClassification,
    *,
    availability_status: DatasetStatus = DatasetStatus.VALIDATED,
    validation_status: ValidationStatus = ValidationStatus.VALIDATED,
) -> DatasetCatalogRecord:
    return DatasetCatalogRecord(
        dataset_id=dataset_id,
        study_area_id=study_area_id,
        dataset_name=dataset_id,
        source_organization="Test source",
        classification=classification,
        availability_status=availability_status,
        validation_status=validation_status,
    )


def _install_metadata(
    monkeypatch,
    areas: list[StudyArea],
    records: list[DatasetCatalogRecord],
) -> None:
    def filtered_records(study_area_id: str | None = None) -> list[DatasetCatalogRecord]:
        if study_area_id is None:
            return records
        return [record for record in records if record.study_area_id == study_area_id]

    monkeypatch.setattr(pages, "list_study_areas", lambda: areas)
    monkeypatch.setattr(pages, "list_catalog", filtered_records)
    monkeypatch.setattr(data_api, "list_study_areas", lambda: areas)
    monkeypatch.setattr(data_api, "list_catalog", filtered_records)


def test_real_and_synthetic_catalog_status_is_consistent_across_pages(
    monkeypatch,
) -> None:
    areas = [
        _study_area("azilal-pilot", "Azilal", DataAvailability.VALIDATED),
        _study_area("demo-area", "Demo area", DataAvailability.DATA_AVAILABLE),
    ]
    records = [
        _dataset("real-boundary", "azilal-pilot", DataClassification.REAL),
        _dataset("synthetic-boundary", "demo-area", DataClassification.SYNTHETIC),
    ]
    _install_metadata(monkeypatch, areas, records)

    with TestClient(app) as client:
        landing = client.get("/")
        workspace = client.get("/workspace")
        status = client.get("/status")
        api_status = client.get("/api/data/status")

    assert "2 study areas configured" in landing.text
    assert "2 of 2 catalog datasets marked validated" in landing.text
    assert "Azilal · Real-data study area · validated" in landing.text
    assert "Demo area · Synthetic demonstration · data available" in landing.text
    assert "Implemented modules" in landing.text
    assert "service capacity" in landing.text
    assert "Study area context" in workspace.text
    assert "azilal-pilot" in workspace.text
    assert "Real-data study area" in workspace.text
    assert "Data availability" in workspace.text
    assert "Validation status" in workspace.text
    assert "Explore platform modules" in workspace.text
    assert "Review datasets, provenance, and validation status." in workspace.text
    assert "View persisted access results" in workspace.text
    assert "Explore persisted equity-priority results" in workspace.text
    assert "Inspect scenarios and reopen persisted planning solutions." in workspace.text
    assert "Configured study areas" in status.text
    assert "Validated catalog datasets" in status.text
    assert "Real datasets" in status.text
    assert "Synthetic datasets" in status.text
    assert "Check separately" in status.text
    assert api_status.json() == {
        "study_area_id": None,
        "study_area_count": 2,
        "dataset_count": 2,
        "validated_dataset_count": 2,
        "real_dataset_count": 1,
        "synthetic_dataset_count": 1,
    }


def test_empty_catalog_and_unavailable_area_are_not_reported_as_ready(
    monkeypatch,
) -> None:
    areas = [_study_area("offline-area", "Offline area", DataAvailability.UNAVAILABLE)]
    _install_metadata(monkeypatch, areas, [])

    with TestClient(app) as client:
        landing = client.get("/")
        workspace = client.get("/workspace")
        status = client.get("/status")

    assert "1 study area configured" in landing.text
    assert "0 of 0 catalog datasets marked validated" in landing.text
    assert "No catalog datasets" in landing.text
    assert "Study-area status: unavailable" in workspace.text
    assert "No datasets are recorded for this study area." in workspace.text
    assert "0 of 0" in status.text
    assert "No catalog data" in status.text


def test_workspace_uses_preferred_real_area_and_preserves_valid_query_area(
    monkeypatch,
) -> None:
    areas = [
        _study_area("demo-area", "Demo area", DataAvailability.DATA_AVAILABLE),
        _study_area("preferred-real", "Pilot area", DataAvailability.VALIDATED),
    ]
    records = [
        _dataset("demo", "demo-area", DataClassification.SYNTHETIC),
        _dataset("pilot", "preferred-real", DataClassification.REAL),
    ]
    _install_metadata(monkeypatch, areas, records)
    monkeypatch.setattr(
        pages,
        "get_settings",
        lambda: SimpleNamespace(preferred_real_pilot_study_area_id="preferred-real"),
    )

    with TestClient(app) as client:
        default_workspace = client.get("/workspace")
        selected_demo = client.get("/workspace?study_area_id=demo-area")

    assert "preferred-real" in default_workspace.text
    assert "Real-data study area" in default_workspace.text
    assert "demo-area" in selected_demo.text
    assert "Synthetic demonstration" in selected_demo.text


def test_workspace_map_reuses_persisted_layers_only_for_fully_validated_catalog(
    monkeypatch,
) -> None:
    area = _study_area("mapped-area", "Mapped area", DataAvailability.VALIDATED)
    records = [
        _dataset("boundary", "mapped-area", DataClassification.REAL),
    ]
    _install_metadata(monkeypatch, [area], records)
    boundary = {
        "type": "FeatureCollection",
        "features": [],
    }
    monkeypatch.setattr(
        pages,
        "_load_accessibility_map_data",
        lambda _directory: (boundary, None, (31.5, -6.5), None),
    )
    loaded_layers: list[dict[str, object] | None] = []
    add_layers = pages._add_accessibility_map_layers

    def capture_layers(map_widget, boundary_geojson, facilities) -> None:
        loaded_layers.append(boundary_geojson)
        add_layers(map_widget, boundary_geojson, facilities)

    monkeypatch.setattr(pages, "_add_accessibility_map_layers", capture_layers)

    with TestClient(app) as client:
        response = client.get("/workspace")

    assert response.status_code == 200
    assert "Geographic overview" in response.text
    assert loaded_layers == [boundary]


def test_workspace_reports_missing_geometry_for_validated_catalog(monkeypatch) -> None:
    area = _study_area("mapped-area", "Mapped area", DataAvailability.VALIDATED)
    records = [_dataset("boundary", "mapped-area", DataClassification.REAL)]
    _install_metadata(monkeypatch, [area], records)
    monkeypatch.setattr(
        pages,
        "_load_accessibility_map_data",
        lambda _directory: (
            None,
            None,
            None,
            "Study-area boundary geometry is missing.",
        ),
    )

    with TestClient(app) as client:
        response = client.get("/workspace")

    assert "Geographic overview" in response.text
    assert "no valid persisted boundary or facility locations" in response.text
    assert "Study-area boundary geometry is missing." in response.text


def test_workspace_does_not_map_unvalidated_data(monkeypatch) -> None:
    area = _study_area("mapped-area", "Mapped area", DataAvailability.DATA_AVAILABLE)
    records = [
        _dataset(
            "downloaded-boundary",
            "mapped-area",
            DataClassification.REAL,
            availability_status=DatasetStatus.DOWNLOADED,
            validation_status=ValidationStatus.NOT_ASSESSED,
        ),
    ]
    _install_metadata(monkeypatch, [area], records)
    map_loader_calls = 0

    def load_map(_directory):
        nonlocal map_loader_calls
        map_loader_calls += 1
        return None, None, None, "Study-area boundary geometry is missing."

    monkeypatch.setattr(pages, "_load_accessibility_map_data", load_map)

    with TestClient(app) as client:
        response = client.get("/workspace")

    assert (
        "Map unavailable: catalog data for this study area is not fully validated." in response.text
    )
    assert "Downloaded 1" in response.text
    assert "Not Assessed 1" in response.text
    assert map_loader_calls == 0


def test_missing_metadata_is_reported_as_empty_configuration(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.setattr(storage, "DATA_ROOT", tmp_path)

    with TestClient(app) as client:
        landing = client.get("/")
        status = client.get("/status")

    assert "No study areas are configured." in landing.text
    assert "0" in status.text
    assert "Not configured" in status.text
    assert "metadata could not be read" not in landing.text


def test_unreadable_metadata_is_reported_as_unknown_not_zero(
    tmp_path: Path,
    monkeypatch,
) -> None:
    metadata_directory = tmp_path / "metadata"
    metadata_directory.mkdir()
    (metadata_directory / "study_areas.json").write_text("{invalid", encoding="utf-8")
    monkeypatch.setattr(storage, "DATA_ROOT", tmp_path)

    with TestClient(app) as client:
        landing = client.get("/")
        workspace = client.get("/workspace")
        status = client.get("/status")

    assert "metadata could not be read" in landing.text
    assert "Study-area status unavailable." in workspace.text
    assert "Unavailable" in status.text
    assert "readiness is unknown" in status.text
