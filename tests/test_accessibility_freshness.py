import json
from dataclasses import replace
from pathlib import Path

import pytest

from app.domain.study_area import DataAvailability, StudyArea
from app.geospatial import service
from app.geospatial.configuration import (
    AccessibilityConfiguration,
    resolve_accessibility_configuration,
)
from app.geospatial.network import AuthoritativeGraphCRSDeclaration


def _prepare_case(
    directory: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[AccessibilityConfiguration, AuthoritativeGraphCRSDeclaration]:
    boundary = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {},
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [
                        [
                            [-6.5, 32.0],
                            [-6.4, 32.0],
                            [-6.4, 32.1],
                            [-6.5, 32.1],
                            [-6.5, 32.0],
                        ]
                    ],
                },
            }
        ],
    }
    (directory / "administrative.geojson").write_text(
        json.dumps(boundary),
        encoding="utf-8",
    )
    (directory / "population.tif").write_bytes(b"isolated population fixture")
    (directory / "facilities.geojson").write_text("{}", encoding="utf-8")
    (directory / "roads.graphml").write_bytes(b"isolated road graph fixture")

    area = StudyArea(
        study_area_id="freshness-test",
        country_name="Example",
        iso_country_code="MA",
        projected_crs="EPSG:32629",
        travel_mode="driving",
        data_availability=DataAvailability.VALIDATED,
    )
    configuration = resolve_accessibility_configuration(area)
    graph_checksum = service.source_checksums(directory)["roads.graphml"]
    declaration = AuthoritativeGraphCRSDeclaration(
        crs="EPSG:4326",
        study_area_id=area.study_area_id,
        dataset_id=f"{area.study_area_id}-roads",
        source_organization="Test source",
        source_url="https://example.test/roads",
        data_format="graphml",
        availability_status="validated",
        validation_status="validated",
        file_checksum=f"sha256:{graph_checksum}",
        verified_checksum=f"sha256:{graph_checksum}",
    )

    monkeypatch.setattr(
        service,
        "get_study_area",
        lambda study_area_id: area if study_area_id == area.study_area_id else None,
    )
    monkeypatch.setattr(
        service,
        "authoritative_road_graph_crs",
        lambda study_area_id, checksum: (
            declaration
            if study_area_id == area.study_area_id
            and checksum == graph_checksum
            else None
        ),
    )
    return configuration, declaration


def _write_current_metadata(
    directory: Path,
    configuration: AccessibilityConfiguration,
    declaration: AuthoritativeGraphCRSDeclaration,
) -> dict[str, object]:
    parameters: dict[str, object] = {
        **configuration.as_metadata(),
        "threshold_minutes": list(configuration.thresholds_minutes),
        "facility_types": [],
        "road_graph_source_crs": declaration.crs,
        "road_graph_crs_provenance": declaration.provenance,
        "configuration_fingerprint": configuration.fingerprint,
    }
    metadata: dict[str, object] = {
        "study_area_id": "freshness-test",
        "algorithm_version": "healthreach-accessibility-v3",
        "dataset_checksums": service.source_checksums(directory),
        "parameters": parameters,
    }
    (directory / "accessibility-analysis.json").write_text(
        json.dumps(metadata),
        encoding="utf-8",
    )
    return metadata


def _save_metadata(directory: Path, metadata: dict[str, object]) -> None:
    (directory / "accessibility-analysis.json").write_text(
        json.dumps(metadata),
        encoding="utf-8",
    )


def test_nested_configuration_fingerprint_is_current(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    configuration, declaration = _prepare_case(tmp_path, monkeypatch)
    _write_current_metadata(tmp_path, configuration, declaration)

    assert service.accessibility_outputs_are_current(tmp_path, configuration) is True


def test_root_level_legacy_fingerprint_is_supported(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    configuration, declaration = _prepare_case(tmp_path, monkeypatch)
    metadata = _write_current_metadata(tmp_path, configuration, declaration)
    parameters = metadata["parameters"]
    assert isinstance(parameters, dict)
    parameters.pop("configuration_fingerprint")
    metadata["configuration_fingerprint"] = configuration.fingerprint
    _save_metadata(tmp_path, metadata)

    assert service.accessibility_outputs_are_current(tmp_path, configuration) is True


def test_legacy_v2_configuration_without_fingerprint_is_supported(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    configuration, declaration = _prepare_case(tmp_path, monkeypatch)
    metadata = _write_current_metadata(tmp_path, configuration, declaration)
    parameters = metadata["parameters"]
    assert isinstance(parameters, dict)
    parameters.pop("configuration_fingerprint")
    metadata["algorithm_version"] = "healthreach-accessibility-v2"
    _save_metadata(tmp_path, metadata)

    assert service.accessibility_outputs_are_current(tmp_path, configuration) is True


def test_current_metadata_without_fingerprint_is_stale(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    configuration, declaration = _prepare_case(tmp_path, monkeypatch)
    metadata = _write_current_metadata(tmp_path, configuration, declaration)
    parameters = metadata["parameters"]
    assert isinstance(parameters, dict)
    parameters.pop("configuration_fingerprint")
    _save_metadata(tmp_path, metadata)

    assert service.accessibility_outputs_are_current(tmp_path, configuration) is False


@pytest.mark.parametrize("fingerprint", ["invalid", "0" * 64])
def test_malformed_or_mismatched_fingerprint_is_stale(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fingerprint: str,
) -> None:
    configuration, declaration = _prepare_case(tmp_path, monkeypatch)
    metadata = _write_current_metadata(tmp_path, configuration, declaration)
    parameters = metadata["parameters"]
    assert isinstance(parameters, dict)
    parameters["configuration_fingerprint"] = fingerprint
    _save_metadata(tmp_path, metadata)

    assert service.accessibility_outputs_are_current(tmp_path, configuration) is False


def test_changed_study_area_configuration_is_stale(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    configuration, declaration = _prepare_case(tmp_path, monkeypatch)
    _write_current_metadata(tmp_path, configuration, declaration)
    changed_configuration = replace(
        configuration,
        thresholds_minutes=(10, 20, 30),
    )

    assert (
        service.accessibility_outputs_are_current(tmp_path, changed_configuration)
        is False
    )


def test_conflicting_legacy_fingerprint_is_stale(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    configuration, declaration = _prepare_case(tmp_path, monkeypatch)
    metadata = _write_current_metadata(tmp_path, configuration, declaration)
    metadata["configuration_fingerprint"] = "0" * 64
    _save_metadata(tmp_path, metadata)

    assert service.accessibility_outputs_are_current(tmp_path, configuration) is False


def test_corrupted_metadata_is_stale(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    configuration, _ = _prepare_case(tmp_path, monkeypatch)
    (tmp_path / "accessibility-analysis.json").write_text("{", encoding="utf-8")

    assert service.accessibility_outputs_are_current(tmp_path, configuration) is False
