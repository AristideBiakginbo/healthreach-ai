"""Isolated tests for the versioned, result-affecting accessibility fingerprint."""

from dataclasses import replace

import pytest

from app.domain.study_area import StudyArea
from app.geospatial.configuration import (
    ACCESSIBILITY_ROUTING_METHOD,
    AccessibilityConfiguration,
    build_result_affecting_fingerprint,
    resolve_accessibility_configuration,
)


def _configuration(
    *,
    study_area_id: str = "fingerprint-area",
    categories: tuple[str, ...] = ("clinic", "doctor", "hospital"),
) -> AccessibilityConfiguration:
    area = StudyArea(
        study_area_id=study_area_id,
        country_name="Test country",
        iso_country_code="GB",
        administrative_region="Test region",
        projected_crs="EPSG:32629",
        travel_mode="driving",
        accessibility_thresholds_minutes=(15, 30, 45, 60),
        population_reference_year=2025,
        road_speed_profile_kmh={"primary": 50.0, "tertiary": 35.0},
        accessibility_facility_categories=categories,
    )
    return resolve_accessibility_configuration(area)


def _checksums() -> dict[str, str]:
    return {
        "roads.graphml": "d" * 64,
        "facilities.geojson": "c" * 64,
        "population.tif": "b" * 64,
        "administrative.geojson": "a" * 64,
    }


def _fingerprint(**overrides: object) -> str:
    configuration = _configuration()
    values: dict[str, object] = {
        "study_area_id": "fingerprint-area",
        "configuration": configuration,
        "dataset_fingerprint": "1" * 64,
        "dataset_checksums": _checksums(),
        "effective_facility_categories": ("clinic", "doctor"),
        "thresholds_minutes": (30,),
        "maximum_population_snap_m": 5000.0,
        "maximum_facility_snap_m": 5000.0,
        "connector_speed_mps": 1.4,
        "algorithm_version": "healthreach-accessibility-v3",
        "population_allocation_method": (
            "source_pixel_values_retained_without_fractional_area_weighting"
        ),
        "routing_method": ACCESSIBILITY_ROUTING_METHOD,
        "road_graph_source_crs": "EPSG:4326",
        "road_graph_crs_provenance": "embedded_graphml",
    }
    values.update(overrides)
    return build_result_affecting_fingerprint(**values)  # type: ignore[arg-type]


def test_identical_configurations_produce_identical_versioned_fingerprints() -> None:
    first = _fingerprint()
    second = _fingerprint()

    assert first == second
    assert len(first) == 64
    assert all(character in "0123456789abcdef" for character in first)


def test_real_facility_selection_change_changes_fingerprint_without_changing_legacy() -> None:
    clinic_and_doctor = _fingerprint(
        effective_facility_categories=("clinic", "doctor"),
    )
    all_three = _fingerprint(
        effective_facility_categories=("clinic", "doctor", "hospital"),
    )

    # The legacy v1 value intentionally retains its original resolved-config-only meaning.
    assert _configuration().fingerprint == _configuration().fingerprint
    assert clinic_and_doctor != all_three


@pytest.mark.parametrize(
    "overrides",
    [
        {"thresholds_minutes": (45,)},
        {"connector_speed_mps": 1.5},
        {"study_area_id": "another-area"},
        {"dataset_fingerprint": "2" * 64},
        {"algorithm_version": "healthreach-accessibility-v4"},
        {"maximum_population_snap_m": 4000.0},
        {"maximum_facility_snap_m": 4000.0},
        {"population_allocation_method": "representative_point_inclusion"},
        {"population_denominator_definition": "another_denominator_definition"},
        {"routing_method": "another_directed_routing_method"},
        {"road_graph_source_crs": "EPSG:3857"},
    ],
)
def test_result_affecting_inputs_change_fingerprint(
    overrides: dict[str, object],
) -> None:
    assert _fingerprint(**overrides) != _fingerprint()


def test_dataset_checksum_change_changes_fingerprint() -> None:
    changed = _checksums()
    changed["facilities.geojson"] = "e" * 64

    assert _fingerprint(dataset_checksums=changed) != _fingerprint()


def test_travel_mode_change_changes_fingerprint() -> None:
    configuration = replace(_configuration(), travel_mode="walking")

    assert _fingerprint(configuration=configuration) != _fingerprint()


@pytest.mark.parametrize(
    "updates",
    [
        {"road_speed_profile_kmh": (("primary", 60.0), ("tertiary", 35.0))},
        {"accessibility_thresholds_minutes": (15, 30, 60)},
        {"metric_crs": "EPSG:32630"},
        {"population_reference_year": 2026},
        {"facility_categories": ("clinic", "doctor")},
    ],
)
def test_resolved_configuration_change_changes_fingerprint(
    updates: dict[str, object],
) -> None:
    configuration = _configuration()
    if "accessibility_thresholds_minutes" in updates:
        configuration = replace(
            configuration,
            thresholds_minutes=updates["accessibility_thresholds_minutes"],  # type: ignore[arg-type]
        )
    else:
        remaining_updates = {
            key: value
            for key, value in updates.items()
            if key != "accessibility_thresholds_minutes"
        }
        configuration = replace(
            configuration,
            **remaining_updates,  # type: ignore[arg-type]
        )

    assert _fingerprint(configuration=configuration) != _fingerprint()


def test_field_and_collection_order_does_not_change_fingerprint() -> None:
    configuration = _configuration()
    reordered_configuration = replace(
        configuration,
        road_speed_profile_kmh=tuple(reversed(configuration.road_speed_profile_kmh)),
    )
    reordered_checksums = dict(reversed(list(_checksums().items())))

    baseline = _fingerprint()
    reordered = _fingerprint(
        configuration=reordered_configuration,
        dataset_checksums=reordered_checksums,
        effective_facility_categories=("doctor", "clinic"),
        thresholds_minutes=(30,),
    )

    assert reordered == baseline


def test_equivalent_snap_number_types_do_not_change_fingerprint() -> None:
    assert _fingerprint(maximum_population_snap_m=5000) == _fingerprint(
        maximum_population_snap_m=5000.0
    )
