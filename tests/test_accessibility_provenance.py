"""Isolated tests for v2 provenance assessment and cross-artifact consistency."""

from __future__ import annotations

import copy
import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from app.agent.orchestrator import recognize_intent
from app.agent.schemas import AgentIntent
from app.data_engineering.schemas import (
    DataClassification,
    DatasetCatalogRecord,
    DatasetStatus,
    ValidationStatus,
)
from app.domain.study_area import StudyArea
from app.geospatial import evidence as evidence_module
from app.geospatial import service
from app.geospatial.configuration import (
    ACCESSIBILITY_CONFIGURATION_FINGERPRINT_VERSION,
    ACCESSIBILITY_POPULATION_DENOMINATOR_DEFINITION,
    ACCESSIBILITY_ROUTING_METHOD,
    build_result_affecting_fingerprint,
    resolve_accessibility_configuration,
)
from app.geospatial.evidence import load_accessibility_evidence
from app.geospatial.network import AuthoritativeGraphCRSDeclaration
from app.ui.accessibility_view import build_accessibility_context_rows


def _make_v2_case(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    (tmp_path / "administrative.geojson").write_text("{}", encoding="utf-8")
    (tmp_path / "population.tif").write_bytes(b"population fixture")
    (tmp_path / "facilities.geojson").write_text("{}", encoding="utf-8")
    (tmp_path / "roads.graphml").write_bytes(b"road fixture")

    area = StudyArea(
        study_area_id="provenance-area",
        country_name="Test country",
        iso_country_code="GB",
        administrative_region="Test region",
        projected_crs="EPSG:32629",
        travel_mode="driving",
        accessibility_thresholds_minutes=(15, 30, 60),
        population_reference_year=2025,
        road_speed_profile_kmh={"primary": 50.0},
        accessibility_facility_categories=("clinic", "hospital"),
    )
    configuration = resolve_accessibility_configuration(area)
    checksums = service.source_checksums(tmp_path)
    graph_checksum = checksums["roads.graphml"]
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
        lambda area_id: area if area_id == area.study_area_id else None,
    )
    monkeypatch.setattr(
        service,
        "authoritative_road_graph_crs",
        lambda area_id, checksum: (
            declaration
            if area_id == area.study_area_id and checksum == graph_checksum
            else None
        ),
    )
    monkeypatch.setattr(
        evidence_module,
        "get_study_area",
        lambda area_id: area if area_id == area.study_area_id else None,
    )
    monkeypatch.setattr(evidence_module, "study_area_directory", lambda _area_id: tmp_path)
    monkeypatch.setattr(
        evidence_module,
        "list_catalog",
        lambda area_id: [
            DatasetCatalogRecord(
                dataset_id=f"{area.study_area_id}-population",
                study_area_id=area.study_area_id,
                dataset_name="WorldPop 2025 population raster",
                source_organization="WorldPop",
                classification=DataClassification.REAL,
                availability_status=DatasetStatus.VALIDATED,
                validation_status=ValidationStatus.VALIDATED,
            )
        ],
    )

    parameters: dict[str, Any] = {
        **configuration.as_metadata(),
        "threshold_minutes": [30],
        "facility_types": ["clinic"],
        "effective_facility_categories": ["clinic"],
        "maximum_population_snap_m": 5000.0,
        "maximum_facility_snap_m": 5000.0,
        "connector_speed_mps": 1.4,
        "population_allocation_method": (
            "source_pixel_values_retained_without_fractional_area_weighting"
        ),
        "population_denominator_definition": (
            ACCESSIBILITY_POPULATION_DENOMINATOR_DEFINITION
        ),
        "routing_method": ACCESSIBILITY_ROUTING_METHOD,
        "road_graph_source_crs": declaration.crs,
        "road_graph_crs_provenance": declaration.provenance,
        "configuration_fingerprint": configuration.fingerprint,
    }
    result_fingerprint = build_result_affecting_fingerprint(
        study_area_id=area.study_area_id,
        configuration=configuration,
        dataset_fingerprint=service._fingerprint_from_checksums(checksums),
        dataset_checksums=checksums,
        effective_facility_categories=("clinic",),
        thresholds_minutes=(30,),
        maximum_population_snap_m=5000.0,
        maximum_facility_snap_m=5000.0,
        connector_speed_mps=1.4,
        algorithm_version="healthreach-accessibility-v3",
        population_allocation_method=(
            "source_pixel_values_retained_without_fractional_area_weighting"
        ),
        population_denominator_definition=ACCESSIBILITY_POPULATION_DENOMINATOR_DEFINITION,
        routing_method=ACCESSIBILITY_ROUTING_METHOD,
        road_graph_source_crs=declaration.crs,
        road_graph_crs_provenance=declaration.provenance,
    )
    parameters["result_fingerprint"] = result_fingerprint
    parameters["result_fingerprint_version"] = (
        ACCESSIBILITY_CONFIGURATION_FINGERPRINT_VERSION
    )
    parameters["dataset_fingerprint"] = service._fingerprint_from_checksums(checksums)
    metadata: dict[str, Any] = {
        "analysis_id": "v2-analysis-id",
        "study_area_id": area.study_area_id,
        "created_at": "2026-12-25T12:00:00+00:00",
        "algorithm_version": "healthreach-accessibility-v3",
        "dataset_checksums": checksums,
        "parameters": parameters,
    }
    metadata["dataset_fingerprint"] = service._fingerprint_from_checksums(checksums)
    (tmp_path / "accessibility-analysis.json").write_text(
        json.dumps(metadata),
        encoding="utf-8",
    )
    return {
        "directory": tmp_path,
        "area": area,
        "configuration": configuration,
        "declaration": declaration,
        "checksums": checksums,
        "metadata": metadata,
    }


def _assess(
    case: dict[str, Any],
    metadata: dict[str, Any] | None = None,
    *,
    configuration: Any = None,
    checksums: dict[str, str] | None = None,
) -> service.AccessibilityProvenanceAssessment:
    return service.assess_accessibility_provenance(
        case["directory"],
        configuration or case["configuration"],
        metadata=copy.deepcopy(case["metadata"] if metadata is None else metadata),
        current_checksums=case["checksums"] if checksums is None else checksums,
        study_area_id=case["area"].study_area_id,
        road_graph_declaration=case["declaration"],
    )


def test_matching_v2_fingerprint_is_current_and_verified(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    case = _make_v2_case(tmp_path, monkeypatch)

    assessment = _assess(case)

    assert assessment.is_current is True
    assert assessment.fingerprint_schema == "accessibility-result-v2"
    assert assessment.result_fingerprint_status == "verified"
    assert assessment.reason == ""


def test_legacy_v1_fingerprint_is_readable_but_not_relabelled_as_v2(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    case = _make_v2_case(tmp_path, monkeypatch)
    metadata = copy.deepcopy(case["metadata"])
    metadata["parameters"].pop("result_fingerprint")
    metadata["parameters"].pop("result_fingerprint_version")
    metadata.pop("dataset_fingerprint", None)

    assessment = _assess(case, metadata)

    assert assessment.is_current is True
    assert assessment.fingerprint_schema == "legacy-configuration-v1"
    assert assessment.result_fingerprint_status == "unavailable"
    assert "not reinterpret" not in assessment.reason
    assert "Legacy configuration fingerprint verified" in assessment.reason


@pytest.mark.parametrize(
    ("parameter", "value"),
    [
        ("effective_facility_categories", ["clinic", "hospital"]),
        ("threshold_minutes", [45]),
        ("connector_speed_mps", 1.6),
        ("maximum_population_snap_m", 4500.0),
        ("maximum_facility_snap_m", 4500.0),
        ("population_allocation_method", "representative_point_inclusion"),
        ("population_denominator_definition", "another_denominator_definition"),
        ("routing_method", "another_routing_method"),
    ],
)
def test_tampered_run_parameter_invalidates_v2_fingerprint(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    parameter: str,
    value: object,
) -> None:
    case = _make_v2_case(tmp_path, monkeypatch)
    metadata = copy.deepcopy(case["metadata"])
    metadata["parameters"][parameter] = value

    assessment = _assess(case, metadata)

    assert assessment.is_current is False
    assert assessment.fingerprint_schema == "accessibility-result-v2"
    assert assessment.result_fingerprint_status == "mismatch"


def test_changed_algorithm_version_invalidates_v2_fingerprint(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    case = _make_v2_case(tmp_path, monkeypatch)
    metadata = copy.deepcopy(case["metadata"])
    metadata["algorithm_version"] = "healthreach-accessibility-v4"

    assessment = _assess(case, metadata)

    assert assessment.is_current is False
    assert assessment.result_fingerprint_status == "mismatch"


def test_changed_resolved_configuration_invalidates_v2_fingerprint(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    case = _make_v2_case(tmp_path, monkeypatch)
    changed_configuration = replace(case["configuration"], metric_crs="EPSG:32630")

    assessment = _assess(case, configuration=changed_configuration)

    assert assessment.is_current is False
    assert assessment.fingerprint_schema == "accessibility-result-v2"
    assert assessment.result_fingerprint_status == "mismatch"


def test_changed_source_dataset_is_stale(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    case = _make_v2_case(tmp_path, monkeypatch)
    (tmp_path / "facilities.geojson").write_text("changed", encoding="utf-8")

    assessment = _assess(case, checksums=service.source_checksums(tmp_path))

    assert assessment.is_current is False
    assert assessment.fingerprint_schema == "accessibility-result-v2"
    assert "checksums" in assessment.reason


@pytest.mark.parametrize(
    "mutate",
    [
        lambda metadata: metadata["parameters"].__setitem__(
            "result_fingerprint", "not-a-sha256"
        ),
        lambda metadata: metadata["parameters"].pop("population_allocation_method"),
        lambda metadata: metadata.__setitem__("result_fingerprint", "0" * 64),
        lambda metadata: metadata["parameters"].__setitem__(
            "configuration_fingerprint", "0" * 64
        ),
        lambda metadata: metadata["parameters"].__setitem__(
            "result_fingerprint_version", "future-fingerprint-schema"
        ),
    ],
    ids=[
        "malformed",
        "missing-v2-parameter",
        "conflicting-root",
        "config-mismatch",
        "unsupported-schema",
    ],
)
def test_incomplete_or_conflicting_v2_metadata_fails_closed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    mutate: Any,
) -> None:
    case = _make_v2_case(tmp_path, monkeypatch)
    metadata = copy.deepcopy(case["metadata"])
    mutate(metadata)

    assessment = _assess(case, metadata)

    assert assessment.is_current is False
    assert assessment.fingerprint_schema == "accessibility-result-v2"
    assert assessment.result_fingerprint_status in {"malformed", "unsupported", "mismatch"}


def _summary(case: dict[str, Any]) -> dict[str, Any]:
    return {
        "analysis_id": case["metadata"]["analysis_id"],
        "study_area_id": case["area"].study_area_id,
        "created_at": case["metadata"]["created_at"],
        "algorithm_version": case["metadata"]["algorithm_version"],
        "total_valid_population": 1000.0,
        "population_reference_year": 2025,
        "facility_categories": ["clinic"],
        "selected_mapped_facility_count": 2,
        "dataset_fingerprint": case["metadata"]["dataset_fingerprint"],
        "coverage": [
            {
                "threshold_min": 30,
                "coverage_percent": 25.0,
                "covered_population": 250.0,
                "outside_population": 450.0,
                "unreachable_population": 280.0,
                "unsnapped_population": 20.0,
                "total_valid_population": 1000.0,
                "weighted_mean_travel_time_s": 1200.0,
            }
        ],
        "limitations": ["Modeled geographic accessibility; not service availability."],
    }


def test_evidence_exposes_one_consistent_context_and_model_complement(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    case = _make_v2_case(tmp_path, monkeypatch)
    summary = _summary(case)

    evidence = load_accessibility_evidence(
        case["area"].study_area_id,
        metadata=case["metadata"],
        summary=summary,
        configuration=case["configuration"],
        current_checksums=case["checksums"],
        assessment=_assess(case),
    )

    assert evidence is not None
    assert evidence.analysis_id == "v2-analysis-id"
    assert evidence.facility_categories == ("clinic",)
    assert evidence.included_facility_count == 2
    assert evidence.travel_mode == "driving"
    assert evidence.population_dataset_label == "WorldPop 2025 population raster"
    assert evidence.total_valid_population == 1000.0
    assert evidence.fingerprint_schema == "accessibility-result-v2"
    assert evidence.result_fingerprint_status == "verified"
    row = evidence.row_for(30)
    assert row is not None
    assert row.coverage_percent == 25.0
    assert row.population_outside_threshold == 750.0
    assert row.reachable_beyond_threshold_population == 450.0
    assert evidence.row_for(60) is None
    assert evidence.row_for(None) == row


def test_presentation_context_contains_required_scientific_context(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    case = _make_v2_case(tmp_path, monkeypatch)
    evidence = load_accessibility_evidence(
        case["area"].study_area_id,
        metadata=case["metadata"],
        summary=_summary(case),
        configuration=case["configuration"],
        current_checksums=case["checksums"],
        assessment=_assess(case),
    )
    assert evidence is not None

    rows = dict(build_accessibility_context_rows(evidence, 30))

    assert rows["Facility categories"] == "clinic"
    assert rows["Included mapped facilities"] == "2"
    assert rows["Travel mode"] == "Driving"
    assert rows["Accessibility threshold"] == "30 minutes"
    assert rows["Population dataset"] == "WorldPop 2025 population raster"
    assert rows["Population denominator"] == "1,000.00 modeled people"
    assert rows["Modeled coverage"] == "25.00%"
    assert rows["Population within modeled threshold"] == "250.00 modeled people"
    assert rows["Population outside the modeled 30-minute accessibility threshold"] == (
        "750.00 modeled people"
    )
    assert rows["Analysis ID"] == "v2-analysis-id"
    assert rows["Analysis timestamp"] == "2026-12-25T12:00:00+00:00"
    assert "verified" in rows["Provenance fingerprint"]


def test_cross_artifact_mismatch_withholds_presentation_context(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    case = _make_v2_case(tmp_path, monkeypatch)
    assessment = _assess(case)

    wrong_analysis = _summary(case)
    wrong_analysis["analysis_id"] = "another-analysis-id"
    wrong_category = _summary(case)
    wrong_category["facility_categories"] = ["clinic", "hospital"]
    wrong_arithmetic = _summary(case)
    wrong_arithmetic["coverage"][0]["coverage_percent"] = 30.0

    for summary in (wrong_analysis, wrong_category, wrong_arithmetic):
        assert (
            load_accessibility_evidence(
                case["area"].study_area_id,
                metadata=case["metadata"],
                summary=summary,
                configuration=case["configuration"],
                current_checksums=case["checksums"],
                assessment=assessment,
            )
            is None
        )


def test_default_accessibility_gap_prompt_keeps_accessibility_evidence_intent() -> None:
    assert (
        recognize_intent("What are the main healthcare accessibility gaps?")
        == AgentIntent.ACCESSIBILITY_GAPS
    )
    assert recognize_intent("What information is missing?") == AgentIntent.DATA_GAPS
