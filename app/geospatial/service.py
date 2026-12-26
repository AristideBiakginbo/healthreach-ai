"""Study-area accessibility orchestration."""

import hashlib
import json
import math
import os
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path
from time import perf_counter
from typing import Literal, cast

import geopandas as gpd
from pyproj import CRS, Transformer

from app.data_engineering.catalog import get_study_area, list_catalog
from app.geospatial.accessibility import compute_accessibility, coverage_summary
from app.geospatial.configuration import (
    ACCESSIBILITY_CONFIGURATION_FINGERPRINT_VERSION,
    ACCESSIBILITY_POPULATION_DENOMINATOR_DEFINITION,
    ACCESSIBILITY_ROUTING_METHOD,
    AccessibilityConfiguration,
    build_result_affecting_fingerprint,
    effective_facility_categories,
    resolve_accessibility_configuration,
)
from app.geospatial.network import (
    AuthoritativeGraphCRSDeclaration,
    apply_travel_times,
    load_graph,
)
from app.geospatial.population import (
    inspect_population_raster,
    raster_to_population_cells,
)
from app.geospatial.schemas import (
    AccessibilityResult,
    PopulationDemandCell,
    ReachabilityStatus,
    SnappingRecord,
)
from app.geospatial.snapping import snap_points

_CONFIGURATION_FINGERPRINT_FIELD = "configuration_fingerprint"
_RESULT_FINGERPRINT_FIELD = "result_fingerprint"

FingerprintSchema = Literal[
    "accessibility-result-v2",
    "legacy-configuration-v1",
    "legacy-v2-compatibility",
    "unavailable",
]
ResultFingerprintStatus = Literal[
    "verified",
    "mismatch",
    "malformed",
    "unsupported",
    "unavailable",
]


@dataclass(frozen=True)
class AccessibilityProvenanceAssessment:
    """Currentness and the exact provenance contract used to establish it."""

    is_current: bool
    reason: str
    fingerprint_schema: FingerprintSchema = "unavailable"
    result_fingerprint_status: ResultFingerprintStatus = "unavailable"


def dataset_fingerprint(directory: str | Path) -> str:
    """Hash required source datasets so cached analyses invalidate safely."""

    return _fingerprint_from_checksums(source_checksums(directory))


def _fingerprint_from_checksums(checksums: dict[str, str]) -> str:
    """Create the dataset identity from an already verified checksum set."""

    digest = hashlib.sha256()
    for name, checksum in checksums.items():
        digest.update(name.encode("utf-8"))
        digest.update(checksum.encode("ascii"))
    return digest.hexdigest()


def source_checksums(directory: str | Path) -> dict[str, str]:
    """Return streaming checksums for every present source artifact."""

    checksums: dict[str, str] = {}
    base = Path(directory)
    for name in (
        "administrative.geojson",
        "population.tif",
        "population.geojson",
        "facilities.geojson",
        "roads.graphml",
    ):
        path = base / name
        if path.is_file():
            file_digest = hashlib.sha256()
            with path.open("rb") as source:
                for chunk in iter(lambda: source.read(1024 * 1024), b""):
                    file_digest.update(chunk)
            checksums[name] = file_digest.hexdigest()
    return checksums


def authoritative_road_graph_crs(
    study_area_id: str,
    verified_sha256: str,
) -> AuthoritativeGraphCRSDeclaration | None:
    """Return only a validated catalog CRS matching the graph's verified checksum."""

    road_records = [
        record
        for record in list_catalog(study_area_id)
        if record.dataset_id == f"{study_area_id}-roads"
    ]
    if len(road_records) != 1:
        return None
    return AuthoritativeGraphCRSDeclaration.from_catalog_record(
        road_records[0],
        study_area_id,
        verified_sha256,
    )


def accessibility_outputs_are_current(
    directory: str | Path,
    configuration: AccessibilityConfiguration | None = None,
) -> bool | None:
    """Compare persisted source and study-area configuration provenance."""

    metadata_path = Path(directory) / "accessibility-analysis.json"
    if not metadata_path.is_file():
        return None
    return assess_accessibility_provenance(
        directory,
        configuration,
    ).is_current


def assess_accessibility_provenance(
    directory: str | Path,
    configuration: AccessibilityConfiguration | None = None,
    *,
    metadata: dict[str, object] | None = None,
    current_checksums: dict[str, str] | None = None,
    study_area_id: str | None = None,
    road_graph_declaration: AuthoritativeGraphCRSDeclaration | None = None,
) -> AccessibilityProvenanceAssessment:
    """Assess currentness without reinterpreting legacy fingerprints as v2.

    New artifacts use ``result_fingerprint`` to bind every result-affecting
    parameter and the verified source checksums. Existing v1 configuration
    fingerprints and legacy v2 artifacts remain readable through their original
    compatibility checks, but are reported with their actual schema and with
    the result-affecting fingerprint explicitly unavailable.
    """

    metadata_path = Path(directory) / "accessibility-analysis.json"
    if metadata is None:
        if not metadata_path.is_file():
            return AccessibilityProvenanceAssessment(
                False,
                "No persisted accessibility metadata was found.",
            )
        try:
            loaded = json.loads(metadata_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return AccessibilityProvenanceAssessment(
                False,
                "Persisted accessibility metadata could not be read.",
            )
        if not isinstance(loaded, dict):
            return AccessibilityProvenanceAssessment(
                False,
                "Persisted accessibility metadata has an invalid format.",
            )
        metadata = loaded
    if not isinstance(metadata, dict):
        return AccessibilityProvenanceAssessment(
            False,
            "Persisted accessibility metadata has an invalid format.",
        )

    schema = fingerprint_schema_from_metadata(metadata)
    saved_checksums = metadata.get("dataset_checksums")
    if current_checksums is None:
        current_checksums = source_checksums(directory)
    if not isinstance(saved_checksums, dict) or saved_checksums != current_checksums:
        return AccessibilityProvenanceAssessment(
            False,
            "Persisted source checksums are missing or do not match the current source files.",
            schema,
        )

    saved_study_area_id = metadata.get("study_area_id")
    if not isinstance(saved_study_area_id, str):
        return AccessibilityProvenanceAssessment(
            False,
            "Persisted accessibility analysis has no valid study-area identifier.",
            schema,
        )
    if study_area_id is not None and saved_study_area_id != study_area_id:
        return AccessibilityProvenanceAssessment(
            False,
            "Persisted accessibility analysis belongs to a different study area.",
            schema,
        )
    road_graph_checksum = saved_checksums.get("roads.graphml")
    if not isinstance(road_graph_checksum, str):
        return AccessibilityProvenanceAssessment(
            False,
            "Persisted accessibility metadata is missing its road-graph checksum.",
            schema,
        )
    try:
        if configuration is None:
            area = get_study_area(saved_study_area_id)
            if area is None:
                return AccessibilityProvenanceAssessment(
                    False,
                    "No configured study area matches the persisted analysis.",
                    schema,
                )
            configuration = resolve_accessibility_configuration(area)
        declaration = road_graph_declaration
        if declaration is None:
            declaration = authoritative_road_graph_crs(
                saved_study_area_id,
                road_graph_checksum,
            )
        parameters = metadata.get("parameters")
        if not isinstance(parameters, dict):
            return AccessibilityProvenanceAssessment(
                False,
                "Persisted accessibility metadata is missing analysis parameters.",
                schema,
            )

        if schema == "accessibility-result-v2":
            return _assess_result_fingerprint(
                Path(directory),
                metadata,
                parameters,
                configuration,
                saved_checksums,
                declaration,
            )

        # Existing v1 configuration fingerprints remain readable under their
        # original semantics. They are never relabeled as result-fingerprint v2.
        nested_present = _CONFIGURATION_FINGERPRINT_FIELD in parameters
        root_present = _CONFIGURATION_FINGERPRINT_FIELD in metadata
        if nested_present or root_present:
            if nested_present:
                saved_fingerprint = parameters[_CONFIGURATION_FINGERPRINT_FIELD]
            else:
                saved_fingerprint = metadata[_CONFIGURATION_FINGERPRINT_FIELD]
            if not _is_valid_configuration_fingerprint(saved_fingerprint):
                return AccessibilityProvenanceAssessment(
                    False,
                    "Persisted configuration fingerprint is invalid.",
                    "legacy-configuration-v1",
                )
            if (
                nested_present
                and root_present
                and metadata[_CONFIGURATION_FINGERPRINT_FIELD] != saved_fingerprint
            ):
                return AccessibilityProvenanceAssessment(
                    False,
                    "Persisted configuration fingerprints do not agree.",
                    "legacy-configuration-v1",
                )
            graph_reason = _road_graph_provenance_reason(
                parameters,
                declaration,
            )
            if graph_reason is not None:
                return AccessibilityProvenanceAssessment(
                    False,
                    graph_reason,
                    "legacy-configuration-v1",
                )
            if saved_fingerprint != configuration.fingerprint:
                return AccessibilityProvenanceAssessment(
                    False,
                    "Study-area configuration changed since this accessibility analysis "
                    "was produced.",
                    "legacy-configuration-v1",
                )
            return AccessibilityProvenanceAssessment(
                True,
                "Legacy configuration fingerprint verified; this artifact predates the "
                "result-affecting fingerprint schema, so its run-specific fingerprint "
                "is unavailable.",
                "legacy-configuration-v1",
            )

        if _legacy_configuration_matches(
            metadata,
            Path(directory),
            configuration,
            road_graph_checksum,
        ):
            return AccessibilityProvenanceAssessment(
                True,
                "Legacy compatibility check passed; this artifact predates the "
                "result-affecting fingerprint schema.",
                "legacy-v2-compatibility",
            )
        return AccessibilityProvenanceAssessment(
            False,
            "Persisted accessibility analysis lacks compatible fingerprint provenance.",
            schema,
        )
    except (OSError, RuntimeError, TypeError, ValueError):
        return AccessibilityProvenanceAssessment(
            False,
            "Persisted accessibility provenance could not be evaluated.",
            schema,
        )


def fingerprint_schema_from_metadata(metadata: dict[str, object]) -> FingerprintSchema:
    parameters = metadata.get("parameters")
    if isinstance(parameters, dict) and isinstance(
        parameters.get(_RESULT_FINGERPRINT_FIELD),
        str,
    ):
        return "accessibility-result-v2"
    configuration_fingerprint = (
        parameters.get(_CONFIGURATION_FINGERPRINT_FIELD)
        if isinstance(parameters, dict)
        else None
    )
    if isinstance(configuration_fingerprint, str) or isinstance(
        metadata.get(_CONFIGURATION_FINGERPRINT_FIELD),
        str,
    ):
        return "legacy-configuration-v1"
    if metadata.get("algorithm_version") == "healthreach-accessibility-v2":
        return "legacy-v2-compatibility"
    return "unavailable"


def _road_graph_provenance_reason(
    parameters: dict[str, object],
    declaration: AuthoritativeGraphCRSDeclaration | None,
) -> str | None:
    saved_graph_crs = parameters.get("road_graph_source_crs")
    saved_graph_provenance = parameters.get("road_graph_crs_provenance")
    if not isinstance(saved_graph_crs, str) or not isinstance(
        saved_graph_provenance,
        str,
    ):
        return "Persisted road-graph CRS provenance is incomplete."
    if declaration is not None and saved_graph_crs != declaration.crs:
        return "Persisted road-graph CRS conflicts with the validated catalog."
    if declaration is None and saved_graph_provenance.startswith("validated_catalog:"):
        return "Catalog road-graph CRS provenance is no longer available."
    if saved_graph_provenance not in {
        "embedded_graphml",
        declaration.provenance if declaration is not None else "",
    }:
        return "Persisted road-graph CRS provenance is unrecognized."
    return None


def _assess_result_fingerprint(
    directory: Path,
    metadata: dict[str, object],
    parameters: dict[str, object],
    configuration: AccessibilityConfiguration,
    saved_checksums: dict[str, object],
    declaration: AuthoritativeGraphCRSDeclaration | None,
) -> AccessibilityProvenanceAssessment:
    stored_version = parameters.get("result_fingerprint_version")
    if (
        stored_version is not None
        and stored_version != ACCESSIBILITY_CONFIGURATION_FINGERPRINT_VERSION
    ):
        return AccessibilityProvenanceAssessment(
            False,
            "Persisted result-affecting fingerprint schema version is unsupported.",
            "accessibility-result-v2",
            "unsupported",
        )
    saved_result_fingerprint = parameters.get(_RESULT_FINGERPRINT_FIELD)
    if not _is_valid_configuration_fingerprint(saved_result_fingerprint):
        return AccessibilityProvenanceAssessment(
            False,
            "Persisted result-affecting fingerprint is malformed.",
            "accessibility-result-v2",
            "malformed",
        )
    root_result_fingerprint = metadata.get(_RESULT_FINGERPRINT_FIELD)
    if (
        isinstance(root_result_fingerprint, str)
        and root_result_fingerprint != saved_result_fingerprint
    ):
        return AccessibilityProvenanceAssessment(
            False,
            "Persisted result-affecting fingerprints do not agree.",
            "accessibility-result-v2",
            "mismatch",
        )
    configuration_fingerprint = parameters.get(_CONFIGURATION_FINGERPRINT_FIELD)
    if isinstance(configuration_fingerprint, str) and (
        configuration_fingerprint != configuration.fingerprint
    ):
        return AccessibilityProvenanceAssessment(
            False,
            "Study-area configuration changed since this accessibility analysis was produced.",
            "accessibility-result-v2",
            "mismatch",
        )
    graph_reason = _road_graph_provenance_reason(parameters, declaration)
    if graph_reason is not None:
        return AccessibilityProvenanceAssessment(
            False,
            graph_reason,
            "accessibility-result-v2",
            "mismatch",
        )

    raw_thresholds = parameters.get("threshold_minutes")
    if (
        not isinstance(raw_thresholds, list)
        or not raw_thresholds
        or not all(type(value) is int and value > 0 for value in raw_thresholds)
    ):
        return AccessibilityProvenanceAssessment(
            False,
            "Result-affecting fingerprint metadata has invalid selected thresholds.",
            "accessibility-result-v2",
            "unsupported",
        )
    raw_categories = parameters.get("effective_facility_categories")
    if raw_categories is None:
        raw_categories = parameters.get("facility_types")
    if not isinstance(raw_categories, list) or not raw_categories or not all(
        isinstance(value, str) and value for value in raw_categories
    ):
        return AccessibilityProvenanceAssessment(
            False,
            "Result-affecting fingerprint metadata has invalid effective facility categories.",
            "accessibility-result-v2",
            "unsupported",
        )
    numeric_parameters: dict[str, float] = {}
    for field in (
        "maximum_population_snap_m",
        "maximum_facility_snap_m",
        "connector_speed_mps",
    ):
        value = parameters.get(field)
        if (
            not isinstance(value, (int, float))
            or isinstance(value, bool)
            or not math.isfinite(float(value))
        ):
            return AccessibilityProvenanceAssessment(
                False,
                f"Result-affecting fingerprint metadata has an invalid {field}.",
                "accessibility-result-v2",
                "unsupported",
            )
        numeric_parameters[field] = float(value)
    algorithm_version = metadata.get("algorithm_version")
    population_allocation_method = parameters.get("population_allocation_method")
    population_denominator_definition = parameters.get(
        "population_denominator_definition"
    )
    routing_method = parameters.get("routing_method")
    road_graph_source_crs = parameters.get("road_graph_source_crs")
    road_graph_crs_provenance = parameters.get("road_graph_crs_provenance")
    if not all(
        isinstance(value, str) and value
        for value in (
            algorithm_version,
            population_allocation_method,
            population_denominator_definition,
            routing_method,
            road_graph_source_crs,
            road_graph_crs_provenance,
        )
    ):
        return AccessibilityProvenanceAssessment(
            False,
            "Result-affecting fingerprint metadata is incomplete.",
            "accessibility-result-v2",
            "unsupported",
        )
    try:
        dataset_fingerprint_value = _fingerprint_from_checksums(
            cast(dict[str, str], saved_checksums)
        )
        expected = build_result_affecting_fingerprint(
            study_area_id=cast(str, metadata["study_area_id"]),
            configuration=configuration,
            dataset_fingerprint=dataset_fingerprint_value,
            dataset_checksums=cast(dict[str, str], saved_checksums),
            effective_facility_categories=tuple(cast(list[str], raw_categories)),
            thresholds_minutes=tuple(cast(list[int], raw_thresholds)),
            maximum_population_snap_m=numeric_parameters["maximum_population_snap_m"],
            maximum_facility_snap_m=numeric_parameters["maximum_facility_snap_m"],
            connector_speed_mps=numeric_parameters["connector_speed_mps"],
            algorithm_version=cast(str, algorithm_version),
            population_allocation_method=cast(str, population_allocation_method),
            population_denominator_definition=cast(
                str,
                population_denominator_definition,
            ),
            routing_method=cast(str, routing_method),
            road_graph_source_crs=cast(str, road_graph_source_crs),
            road_graph_crs_provenance=cast(str, road_graph_crs_provenance),
        )
        if expected != saved_result_fingerprint:
            return AccessibilityProvenanceAssessment(
                False,
                "Recorded result-affecting fingerprint does not match the current "
                "source data, study-area configuration, and run parameters.",
                "accessibility-result-v2",
                "mismatch",
            )
    except (KeyError, TypeError, ValueError, OverflowError):
        return AccessibilityProvenanceAssessment(
            False,
            "Result-affecting fingerprint metadata could not be evaluated.",
            "accessibility-result-v2",
            "unsupported",
        )
    return AccessibilityProvenanceAssessment(
        True,
        "",
        "accessibility-result-v2",
        "verified",
    )


def _is_valid_configuration_fingerprint(value: object) -> bool:
    return (
        isinstance(value, str)
        and len(value) == 64
        and all(character in "0123456789abcdef" for character in value)
    )


def _legacy_configuration_matches(
    metadata: dict[str, object],
    directory: Path,
    configuration: AccessibilityConfiguration,
    road_graph_checksum: str,
) -> bool:
    """Keep v2 results current only when their implicit defaults still match."""

    if (
        metadata.get("algorithm_version") != "healthreach-accessibility-v2"
        or configuration.travel_mode != "driving"
        or configuration.road_speed_profile_source != "legacy_compatibility_profile"
        or configuration.facility_categories
    ):
        return False
    study_area_id = metadata.get("study_area_id")
    if not isinstance(study_area_id, str) or authoritative_road_graph_crs(
        study_area_id,
        road_graph_checksum,
    ) is None:
        return False
    parameters = metadata.get("parameters")
    if not isinstance(parameters, dict):
        return False
    saved_thresholds = parameters.get("threshold_minutes")
    saved_facility_types = parameters.get("facility_types")
    if (
        parameters.get("travel_mode") != "driving"
        or not isinstance(saved_thresholds, list)
        or not saved_thresholds
        or not all(
            isinstance(value, int) and not isinstance(value, bool)
            for value in saved_thresholds
        )
        or not set(saved_thresholds) <= set(configuration.thresholds_minutes)
        or not isinstance(saved_facility_types, list)
        or not all(isinstance(value, str) for value in saved_facility_types)
    ):
        return False

    try:
        boundary_path = directory / "administrative.geojson"
        boundary = gpd.read_file(boundary_path)
        if boundary.crs is None or boundary.empty:
            return False
        bounds = boundary.to_crs("EPSG:4326").total_bounds
        longitude = (float(bounds[0]) + float(bounds[2])) / 2
        latitude = (float(bounds[1]) + float(bounds[3])) / 2
        zone = max(1, min(60, int((longitude + 180) // 6) + 1))
        epsg = (32600 if latitude >= 0 else 32700) + zone
        legacy_metric_crs = CRS.from_epsg(epsg)
        current_metric_crs = CRS.from_user_input(configuration.metric_crs)
    except (OSError, TypeError, ValueError):
        return False
    return current_metric_crs.equals(legacy_metric_crs)


def run_accessibility(
    study_area_id: str,
    study_area_directory: str | Path,
    threshold_minutes: tuple[int, ...] | None = None,
    facility_types: tuple[str, ...] = (),
    maximum_population_snap_m: float = 5000.0,
    maximum_facility_snap_m: float = 5000.0,
    connector_speed_mps: float = 1.4,
) -> dict[str, object]:
    """Run analysis using validated study-area settings and bounded caching."""

    study_area = get_study_area(study_area_id)
    if study_area is None:
        raise ValueError(f"No configured study area matches '{study_area_id}'.")
    configuration = resolve_accessibility_configuration(study_area)
    selected_thresholds = (
        configuration.thresholds_minutes
        if threshold_minutes is None
        else tuple(threshold_minutes)
    )
    if not selected_thresholds:
        raise ValueError("Select at least one configured accessibility threshold.")
    if len(set(selected_thresholds)) != len(selected_thresholds):
        raise ValueError("Accessibility thresholds must be unique.")
    if any(value not in configuration.thresholds_minutes for value in selected_thresholds):
        available = ", ".join(str(value) for value in configuration.thresholds_minutes)
        raise ValueError(
            f"Requested threshold is not configured for this study area. "
            f"Choose from: {available} minutes."
        )
    if len(set(facility_types)) != len(facility_types):
        raise ValueError("Facility categories must be unique.")
    if configuration.facility_categories and not set(facility_types) <= set(
        configuration.facility_categories
    ):
        available = ", ".join(configuration.facility_categories)
        raise ValueError(
            f"Requested facility category is not configured for this study area. "
            f"Choose from: {available}."
        )

    checksums = source_checksums(study_area_directory)
    fingerprint = _fingerprint_from_checksums(checksums)
    road_graph_sha256 = checksums.get("roads.graphml")
    declared_road_crs = (
        authoritative_road_graph_crs(study_area_id, road_graph_sha256)
        if road_graph_sha256 is not None
        else None
    )
    core = _run_accessibility_cached(
        study_area_id,
        str(study_area_directory),
        facility_types,
        maximum_population_snap_m,
        maximum_facility_snap_m,
        connector_speed_mps,
        fingerprint,
        declared_road_crs,
        configuration,
    )
    summary = dict(core)
    results = summary.pop("_accessibility_results")
    assert isinstance(results, list)
    cells = summary.pop("_population_cells")
    assert isinstance(cells, list)
    snapping_records = summary.pop("_population_snapping_records")
    assert isinstance(snapping_records, list)
    population_quality = cast(
        dict[str, int | float | str | None],
        summary.pop("_population_quality"),
    )

    total_valid_population = cast(float, summary["total_valid_population"])
    unsnapped_population = cast(float, summary["unsnapped_population"])
    coverage = [
        coverage_summary(
            results,
            total_valid_population,
            threshold,
            unsnapped_population,
        ).model_dump(mode="json")
        for threshold in selected_thresholds
    ]
    summary["coverage"] = coverage

    reachable_times = [
        float(result.total_travel_time_s)
        for result in results
        if isinstance(result, AccessibilityResult)
        and result.total_travel_time_s is not None
        and result.reachability_status == ReachabilityStatus.REACHABLE
    ]
    summary["weighted_travel_time_seconds"] = {
        "sample_count": len(reachable_times),
        "minimum_seconds": min(reachable_times) if reachable_times else None,
        "maximum_seconds": max(reachable_times) if reachable_times else None,
    }
    summary["dataset_fingerprint"] = fingerprint
    population_allocation_method = str(
        population_quality.get("cell_population_allocation") or ""
    )
    if not population_allocation_method:
        raise ValueError("Population allocation method is unavailable for fingerprinting.")
    result_fingerprint = build_result_affecting_fingerprint(
        study_area_id=study_area_id,
        configuration=configuration,
        dataset_fingerprint=fingerprint,
        dataset_checksums=checksums,
        effective_facility_categories=tuple(
            cast(list[str], summary["facility_categories"])
        ),
        thresholds_minutes=tuple(selected_thresholds),
        maximum_population_snap_m=maximum_population_snap_m,
        maximum_facility_snap_m=maximum_facility_snap_m,
        connector_speed_mps=connector_speed_mps,
        algorithm_version=cast(str, summary["algorithm_version"]),
        population_allocation_method=population_allocation_method,
        population_denominator_definition=ACCESSIBILITY_POPULATION_DENOMINATOR_DEFINITION,
        routing_method=ACCESSIBILITY_ROUTING_METHOD,
        road_graph_source_crs=cast(str, summary["road_graph_source_crs"]),
        road_graph_crs_provenance=cast(str, summary["road_graph_crs_provenance"]),
    )
    summary["result_fingerprint"] = result_fingerprint
    summary["result_fingerprint_version"] = (
        ACCESSIBILITY_CONFIGURATION_FINGERPRINT_VERSION
    )
    directory = Path(study_area_directory)
    checksums = source_checksums(directory)
    parameters = {
        **configuration.as_metadata(),
        "threshold_minutes": list(selected_thresholds),
        "facility_types": list(facility_types),
        "maximum_population_snap_m": maximum_population_snap_m,
        "maximum_facility_snap_m": maximum_facility_snap_m,
        "connector_speed_mps": connector_speed_mps,
        "effective_facility_categories": summary["facility_categories"],
        "population_allocation_method": population_allocation_method,
        "population_denominator_definition": (
            ACCESSIBILITY_POPULATION_DENOMINATOR_DEFINITION
        ),
        "routing_method": ACCESSIBILITY_ROUTING_METHOD,
        "result_fingerprint_version": ACCESSIBILITY_CONFIGURATION_FINGERPRINT_VERSION,
        "road_graph_source_crs": summary["road_graph_source_crs"],
        "road_graph_crs_provenance": summary["road_graph_crs_provenance"],
        _CONFIGURATION_FINGERPRINT_FIELD: configuration.fingerprint,
        _RESULT_FINGERPRINT_FIELD: result_fingerprint,
        "algorithm_version": summary["algorithm_version"],
    }
    analysis_id = hashlib.sha256(
        json.dumps(
            {
                "study_area_id": study_area_id,
                "dataset_checksums": checksums,
                "parameters": parameters,
                _CONFIGURATION_FINGERPRINT_FIELD: parameters.get(
                    _CONFIGURATION_FINGERPRINT_FIELD
                ),
            },
            sort_keys=True,
        ).encode("utf-8")
    ).hexdigest()[:24]
    created_at = datetime.now(UTC).isoformat()
    summary["analysis_id"] = analysis_id
    summary["created_at"] = created_at
    summary["dataset_checksums"] = checksums
    summary["analysis_parameters"] = parameters
    _persist_accessibility_outputs(
        directory,
        study_area_id,
        analysis_id,
        created_at,
        parameters,
        checksums,
        summary,
        cells,
        results,
        snapping_records,
        population_quality,
    )
    return summary


def _persist_accessibility_outputs(
    directory: Path,
    study_area_id: str,
    analysis_id: str,
    created_at: str,
    parameters: dict[str, object],
    checksums: dict[str, str],
    summary: dict[str, object],
    cells: list[PopulationDemandCell],
    results: list[AccessibilityResult],
    snapping_records: list[SnappingRecord],
    population_quality: dict[str, int | float | str | None],
) -> None:
    """Write reusable cell geometries once and compact analysis provenance."""

    cell_by_id = {cell.cell_id: cell for cell in cells}
    result_by_id = {result.cell_id: result for result in results}
    snap_by_id = {record.source_id: record for record in snapping_records}
    rows: list[dict[str, object]] = []
    for cell_id, cell in cell_by_id.items():
        result = result_by_id.get(cell_id)
        snap = snap_by_id.get(cell_id)
        if result is None or snap is None:
            raise ValueError(f"Accessibility result missing for demand cell {cell_id}")
        rows.append(
            {
                "cell_id": cell_id,
                "study_area_id": study_area_id,
                "analysis_id": analysis_id,
                "population": cell.population,
                "reference_year": cell.reference_year,
                "longitude": cell.longitude,
                "latitude": cell.latitude,
                "road_node": result.road_node,
                "snapping_distance_m": result.snapping_distance_m,
                "snapping_status": snap.status,
                "nearest_facility_id": result.nearest_facility_id,
                "network_travel_time_s": result.network_travel_time_s,
                "connector_travel_time_s": result.connector_travel_time_s,
                "total_travel_time_s": result.total_travel_time_s,
                "reachability_status": result.reachability_status.value,
                "geometry_wkt": cell.geometry_wkt,
            }
        )

    cells_path = directory / "accessibility-cells.parquet"
    cells_temporary = directory / "accessibility-cells.tmp.parquet"
    if rows:
        frame = gpd.GeoDataFrame(
            rows,
            geometry=gpd.GeoSeries.from_wkt(
                [str(row.pop("geometry_wkt")) for row in rows],
                crs="EPSG:4326",
            ),
            crs="EPSG:4326",
        )
        frame.to_parquet(cells_temporary, index=False)
        os.replace(cells_temporary, cells_path)
    else:
        cells_path.unlink(missing_ok=True)

    catalog = list_catalog(study_area_id)
    classifications = sorted({item.classification.value for item in catalog})
    metadata = {
        "analysis_id": analysis_id,
        "study_area_id": study_area_id,
        "created_at": created_at,
        "algorithm_version": parameters["algorithm_version"],
        "dataset_checksums": checksums,
        "dataset_fingerprint": summary["dataset_fingerprint"],
        "result_fingerprint": parameters["result_fingerprint"],
        "result_fingerprint_version": parameters["result_fingerprint_version"],
        "parameters": parameters,
        "data_classification": (
            classifications[0] if len(classifications) == 1 else "mixed_or_unknown"
        ),
        "spatial_unit_type": "population_raster_cell",
        "selected_mapped_facility_count": summary["selected_mapped_facility_count"],
        "population_quality": population_quality,
        "administrative_unit_count": _administrative_unit_count(directory),
        "cell_results_path": cells_path.name if rows else None,
        "limitations": cast(list[str], summary["limitations"]),
    }
    metadata_path = directory / "accessibility-analysis.json"
    metadata_temporary = directory / "accessibility-analysis.tmp.json"
    metadata_temporary.write_text(
        json.dumps(metadata, indent=2, allow_nan=False),
        encoding="utf-8",
    )
    os.replace(metadata_temporary, metadata_path)
    summary_path = directory / "accessibility-summary.json"
    summary_temporary = directory / "accessibility-summary.tmp.json"
    summary_temporary.write_text(
        json.dumps(summary, indent=2, allow_nan=False),
        encoding="utf-8",
    )
    os.replace(summary_temporary, summary_path)


def _administrative_unit_count(directory: Path) -> int | None:
    boundary_path = directory / "administrative.geojson"
    if not boundary_path.is_file():
        return None
    return len(gpd.read_file(boundary_path))


@lru_cache(maxsize=8)
def _run_accessibility_cached(
    study_area_id: str,
    study_area_directory: str,
    facility_types: tuple[str, ...],
    maximum_population_snap_m: float,
    maximum_facility_snap_m: float,
    connector_speed_mps: float,
    fingerprint: str,
    declared_road_crs: AuthoritativeGraphCRSDeclaration | None,
    configuration: AccessibilityConfiguration,
) -> dict[str, object]:
    """Cache route results by source files and every effective area setting."""

    timing: dict[str, float] = {}
    started = perf_counter()
    directory = Path(study_area_directory)
    boundary_path = directory / "administrative.geojson"
    population_path = directory / "population.tif"
    facilities_path = directory / "facilities.geojson"
    graph_path = directory / "roads.graphml"

    graph_started = perf_counter()
    graph = apply_travel_times(
        load_graph(graph_path, declared_road_crs),
        configuration.road_speed_profile,
    )
    timing["graph_load_s"] = perf_counter() - graph_started

    population_started = perf_counter()
    if population_path.is_file():
        cells, excluded_population = raster_to_population_cells(
            population_path,
            study_area_id,
            boundary_path,
            configuration.population_reference_year,
        )
        population_quality = inspect_population_raster(population_path)
        population_quality["processed_positive_demand_cell_count"] = len(cells)
        population_quality["cell_population_allocation"] = (
            "Source pixel values retained without fractional area weighting."
        )
        population_quality["out_of_area_population"] = excluded_population
    else:
        population_csv = directory / "population.geojson"
        if not population_csv.is_file():
            raise FileNotFoundError("No population raster or population GeoJSON found")
        population_source = gpd.read_file(population_csv)
        if population_source.crs is None:
            raise ValueError("Population GeoJSON is missing CRS")
        population_frame = population_source.to_crs("EPSG:4326")
        boundary_source = gpd.read_file(boundary_path)
        if boundary_source.crs is None:
            raise ValueError("Study-area boundary is missing CRS")
        if boundary_source.empty:
            raise ValueError("Study-area boundary is empty")
        boundary_geometry = (
            boundary_source.to_crs("EPSG:4326").geometry.union_all()
        )
        if boundary_geometry.is_empty or not boundary_geometry.is_valid:
            raise ValueError("Study-area boundary geometry is invalid")
        cells = []
        observed_zero_count = 0
        invalid_population_count = 0
        invalid_geometry_count = 0
        out_of_area_population = 0.0
        out_of_area_cell_count = 0
        seen_cell_ids: set[str] = set()
        for _, row in population_frame.iterrows():
            try:
                population = float(row["population"])
            except (TypeError, ValueError):
                invalid_population_count += 1
                continue
            if not math.isfinite(population) or population < 0:
                invalid_population_count += 1
                continue
            if population == 0:
                observed_zero_count += 1
                continue
            source_geometry = row.geometry
            if (
                source_geometry is None
                or source_geometry.is_empty
                or not source_geometry.is_valid
            ):
                invalid_geometry_count += 1
                continue
            point = source_geometry.representative_point()
            if not boundary_geometry.covers(point):
                out_of_area_population += population
                out_of_area_cell_count += 1
                continue
            source_id = row.get("cell_id")
            cell_id = (
                str(source_id)
                if source_id is not None
                and str(source_id).strip().lower() not in ("", "nan", "<na>")
                else (
                    f"{study_area_id}-pop-{round(point.x, 7):.7f}"
                    f"-{round(point.y, 7):.7f}"
                )
            )
            if cell_id in seen_cell_ids:
                raise ValueError(f"duplicate population cell identifier: {cell_id}")
            seen_cell_ids.add(cell_id)
            raw_year = row.get("reference_year")
            try:
                year_value = float(raw_year)
                source_reference_year = (
                    int(year_value) if math.isfinite(year_value) else None
                )
            except (TypeError, ValueError):
                source_reference_year = None
            cells.append(
                PopulationDemandCell(
                    cell_id=cell_id,
                    study_area_id=study_area_id,
                    population=population,
                    longitude=float(point.x),
                    latitude=float(point.y),
                    reference_year=(
                        configuration.population_reference_year
                        if configuration.population_reference_year is not None
                        else source_reference_year
                    ),
                    geometry_wkt=source_geometry.intersection(boundary_geometry).wkt,
                )
            )
        excluded_population = out_of_area_population
        population_quality = {
            "source_record_count": len(population_frame),
            "processed_positive_demand_cell_count": len(cells),
            "observed_zero_cell_count": observed_zero_count,
            "invalid_population_cell_count": invalid_population_count,
            "invalid_geometry_cell_count": invalid_geometry_count,
            "out_of_area_population": out_of_area_population,
            "out_of_area_cell_count": out_of_area_cell_count,
            "nodata_cell_count": None,
            "cell_population_allocation": (
                "Feature population assigned by representative-point inclusion."
            ),
        }
    timing["population_preprocess_s"] = perf_counter() - population_started

    facilities = gpd.read_file(facilities_path).to_crs("EPSG:4326")
    if "facility_type" not in facilities.columns:
        raise ValueError(
            "Facility dataset is missing the required facility_type category field."
        )
    available_categories = {
        str(value).strip()
        for value in facilities["facility_type"].dropna().tolist()
        if str(value).strip()
    }
    configured_categories = set(configuration.facility_categories)
    allowed_categories = set(
        effective_facility_categories(configuration, tuple(available_categories))
    )
    requested_categories = set(facility_types)
    if requested_categories and not requested_categories <= allowed_categories:
        unknown_categories = ", ".join(sorted(requested_categories - allowed_categories))
        raise ValueError(
            f"Facility category is not available for this study area: {unknown_categories}."
        )
    if facility_types:
        facilities = facilities[facilities["facility_type"].isin(facility_types)].copy()
    elif configured_categories:
        facilities = facilities[
            facilities["facility_type"].isin(configured_categories)
        ].copy()

    geographic_to_projected = Transformer.from_crs(
        "EPSG:4326",
        configuration.metric_crs,
        always_xy=True,
    )

    projected_nodes: dict[str, tuple[float, float]] = {}
    for node_id, data in graph.nodes(data=True):
        longitude = float(data.get("x", 0))
        latitude = float(data.get("y", 0))
        projected_x, projected_y = geographic_to_projected.transform(
            longitude,
            latitude,
        )
        projected_nodes[str(node_id)] = (projected_x, projected_y)

    snapping_started = perf_counter()
    population_points = [
        (
            cell.cell_id,
            *geographic_to_projected.transform(cell.longitude, cell.latitude),
        )
        for cell in cells
    ]
    population_snap_records, population_nodes = snap_points(
        population_points,
        projected_nodes,
        maximum_population_snap_m,
        "population",
    )
    population_populations = {cell.cell_id: cell.population for cell in cells}
    population_node_distances = {
        record.source_id: record.snapping_distance_m or 0.0
        for record in population_snap_records
        if record.road_node is not None
    }

    facility_points = [
        (
            str(row["source_id"]),
            *geographic_to_projected.transform(
                float(row.geometry.centroid.x),
                float(row.geometry.centroid.y),
            ),
        )
        for _, row in facilities.iterrows()
    ]
    facility_snap_records, facility_nodes = snap_points(
        facility_points,
        projected_nodes,
        maximum_facility_snap_m,
        "facility",
    )
    facility_node_distances = {
        record.source_id: record.snapping_distance_m or 0.0
        for record in facility_snap_records
        if record.road_node is not None
    }
    timing["snapping_s"] = perf_counter() - snapping_started

    routing_started = perf_counter()
    results = compute_accessibility(
        graph,
        population_nodes,
        facility_nodes,
        population_populations,
        population_node_distances,
        facility_node_distances,
        connector_speed_mps,
    )
    unsnapped_cells = [record for record in population_snap_records if record.status != "snapped"]
    unsnapped_population = sum(
        population_populations.get(record.source_id, 0.0) for record in unsnapped_cells
    )
    for record in unsnapped_cells:
        results.append(
            AccessibilityResult(
                cell_id=record.source_id,
                population=population_populations.get(record.source_id, 0.0),
                road_node=None,
                snapping_distance_m=record.snapping_distance_m,
                nearest_facility_id=None,
                network_travel_time_s=None,
                connector_travel_time_s=None,
                total_travel_time_s=None,
                reachability_status=ReachabilityStatus.UNSNAPPED,
            )
        )
    total_valid_population = sum(population_populations.values())
    timing["routing_s"] = perf_counter() - routing_started

    timing["total_s"] = perf_counter() - started

    reachable_times = [
        float(result.total_travel_time_s)
        for result in results
        if result.total_travel_time_s is not None
        and result.reachability_status == ReachabilityStatus.REACHABLE
    ]
    return {
        "study_area_id": study_area_id,
        "algorithm_version": "healthreach-accessibility-v3",
        "road_graph_source_crs": graph.graph["healthreach_source_crs"],
        "road_graph_crs_provenance": graph.graph["healthreach_crs_provenance"],
        "travel_mode": configuration.travel_mode,
        "metric_crs": configuration.metric_crs,
        "population_reference_year": configuration.population_reference_year,
        "road_speed_profile_kmh": configuration.road_speed_profile,
        "road_speed_profile_source": configuration.road_speed_profile_source,
        "facility_categories": sorted(allowed_categories),
        "facility_categories_source": configuration.facility_categories_source,
        _CONFIGURATION_FINGERPRINT_FIELD: configuration.fingerprint,
        "connector_model": f"distance / {connector_speed_mps:g} m/s",
        "maximum_population_snap_m": maximum_population_snap_m,
        "maximum_facility_snap_m": maximum_facility_snap_m,
        "demand_cell_count": len(cells),
        "total_valid_population": total_valid_population,
        "excluded_population": excluded_population,
        "unsnapped_population": unsnapped_population,
        "selected_mapped_facility_count": len(facility_nodes),
        "snapped_facility_count": len(facility_nodes),
        "coverage": [],
        "reachability_counts": {
            status.value: sum(1 for result in results if result.reachability_status == status)
            for status in ReachabilityStatus
        },
        "population_reachability": {
            status.value: sum(
                result.population for result in results if result.reachability_status == status
            )
            for status in ReachabilityStatus
        },
        "weighted_travel_time_seconds": {
            "sample_count": len(reachable_times),
        },
        "timing_seconds": timing,
        "limitations": (
            "OSM coverage may be incomplete.",
            "Population is modeled and snapped to the road graph.",
            "Travel speeds are parsed limits or documented road-category estimates.",
            "Connector costs are modeling assumptions.",
            "Network times do not establish actual service availability.",
        ),
        "_accessibility_results": results,
        "_population_cells": cells,
        "_population_snapping_records": population_snap_records,
        "_population_quality": population_quality,
    }
