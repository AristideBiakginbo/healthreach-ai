"""Read a single, cross-checked accessibility presentation context.

This module never computes accessibility. It validates that the compact
metadata and summary describe the same analysis before exposing any values to
the UI, priority engine, landing preview, or assistant tools.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from app.data_engineering.catalog import get_study_area, list_catalog
from app.data_engineering.storage import study_area_directory
from app.geospatial.configuration import AccessibilityConfiguration
from app.geospatial.service import (
    AccessibilityProvenanceAssessment,
    FingerprintSchema,
    ResultFingerprintStatus,
    assess_accessibility_provenance,
    fingerprint_schema_from_metadata,
)


@dataclass(frozen=True)
class AccessibilityThresholdEvidence:
    """One persisted coverage row with its model complement made explicit."""

    threshold_minutes: int
    coverage_percent: float | None
    covered_population: float | None
    population_outside_threshold: float | None
    reachable_beyond_threshold_population: float | None
    unreachable_population: float | None
    unsnapped_population: float | None
    total_valid_population: float | None
    weighted_mean_travel_time_s: float | None


@dataclass(frozen=True)
class AccessibilityEvidence:
    """Validated provenance shared by every accessibility presentation."""

    study_area_id: str
    study_area_name: str
    analysis_id: str
    created_at: str | None
    algorithm_version: str | None
    facility_categories: tuple[str, ...]
    included_facility_count: int | None
    travel_mode: str | None
    connector_speed_mps: float | None
    population_dataset_label: str
    population_dataset_id: str | None
    population_reference_year: int | None
    total_valid_population: float | None
    configuration_fingerprint: str | None
    result_fingerprint: str | None
    dataset_fingerprint: str | None
    fingerprint_schema: FingerprintSchema
    result_fingerprint_status: ResultFingerprintStatus
    currentness_reason: str
    coverage: tuple[AccessibilityThresholdEvidence, ...]
    limitations: tuple[str, ...] = ()

    def row_for(self, threshold_minutes: int | None) -> AccessibilityThresholdEvidence | None:
        """Return an exact threshold row without silently substituting another."""

        if threshold_minutes is not None:
            return next(
                (row for row in self.coverage if row.threshold_minutes == threshold_minutes),
                None,
            )
        preferred = next(
            (row for row in self.coverage if row.threshold_minutes == 30),
            None,
        )
        return preferred or (self.coverage[0] if self.coverage else None)


def _read_json(path: Path) -> dict[str, object] | None:
    if not path.is_file():
        return None
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return cast(dict[str, object], loaded) if isinstance(loaded, dict) else None


def _finite_number(value: object) -> float | None:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        number = float(value)
        if math.isfinite(number):
            return number
    return None


def _positive_integer(value: object) -> int | None:
    if type(value) is int and value > 0:
        return value
    return None


def _string_tuple(value: object) -> tuple[str, ...] | None:
    if not isinstance(value, (list, tuple)):
        return None
    strings = tuple(sorted({item for item in value if isinstance(item, str) and item}))
    if len(strings) != len(value):
        return None
    return strings


def _threshold_row(
    raw: dict[str, object],
    total_valid_population: float | None,
) -> AccessibilityThresholdEvidence | None:
    threshold = _positive_integer(raw.get("threshold_min"))
    if threshold is None:
        return None
    covered = _finite_number(raw.get("covered_population"))
    coverage_percent = _finite_number(raw.get("coverage_percent"))
    row_total = _finite_number(raw.get("total_valid_population"))
    if (
        row_total is not None
        and total_valid_population is not None
        and not math.isclose(row_total, total_valid_population, rel_tol=1e-12, abs_tol=1e-9)
    ):
        return None
    denominator = row_total if row_total is not None else total_valid_population
    outside: float | None = None
    if covered is not None and denominator is not None:
        outside = max(0.0, denominator - covered)
    if (
        covered is not None
        and coverage_percent is not None
        and denominator is not None
        and denominator > 0
        and not math.isclose(
            100.0 * covered / denominator,
            coverage_percent,
            rel_tol=1e-10,
            abs_tol=1e-9,
        )
    ):
        return None
    return AccessibilityThresholdEvidence(
        threshold_minutes=threshold,
        coverage_percent=coverage_percent,
        covered_population=covered,
        population_outside_threshold=outside,
        reachable_beyond_threshold_population=_finite_number(
            raw.get("outside_population")
        ),
        unreachable_population=_finite_number(raw.get("unreachable_population")),
        unsnapped_population=_finite_number(raw.get("unsnapped_population")),
        total_valid_population=denominator,
        weighted_mean_travel_time_s=_finite_number(
            raw.get("weighted_mean_travel_time_s")
        ),
    )


def _population_dataset(
    study_area_id: str,
) -> tuple[str | None, str]:
    try:
        records = list_catalog(study_area_id)
    except (OSError, ValueError):
        return None, "Unavailable"
    record = next(
        (item for item in records if item.dataset_id == f"{study_area_id}-population"),
        None,
    )
    if record is None:
        return None, "Unavailable"
    return record.dataset_id, record.dataset_name


def load_accessibility_evidence(
    study_area_id: str,
    *,
    metadata: dict[str, object] | None = None,
    summary: dict[str, object] | None = None,
    configuration: AccessibilityConfiguration | None = None,
    current_checksums: dict[str, str] | None = None,
    assessment: AccessibilityProvenanceAssessment | None = None,
    assume_current: bool | None = None,
) -> AccessibilityEvidence | None:
    """Load one verified evidence context, or return ``None`` when inconsistent.

    ``assessment`` and ``current_checksums`` let the map loader reuse the work
    it already performed. ``assume_current`` is reserved for legacy UI callers
    that have already checked ``accessibility_outputs_are_current``.
    """

    area = get_study_area(study_area_id)
    if area is None:
        return None
    directory = study_area_directory(study_area_id)
    if metadata is None:
        metadata = _read_json(directory / "accessibility-analysis.json")
    if summary is None:
        summary = _read_json(directory / "accessibility-summary.json")
    if metadata is None or summary is None:
        return None

    analysis_id = metadata.get("analysis_id")
    if (
        not isinstance(analysis_id, str)
        or not analysis_id
        or summary.get("analysis_id") != analysis_id
        or metadata.get("study_area_id") != study_area_id
        or summary.get("study_area_id") != study_area_id
    ):
        return None
    metadata_time = metadata.get("created_at")
    summary_time = summary.get("created_at")
    if not isinstance(metadata_time, str) or not metadata_time:
        return None
    if summary_time is not None and summary_time != metadata_time:
        return None
    metadata_algorithm = metadata.get("algorithm_version")
    summary_algorithm = summary.get("algorithm_version")
    if (
        not isinstance(metadata_algorithm, str)
        or not metadata_algorithm
        or (
            summary_algorithm is not None
            and summary_algorithm != metadata_algorithm
        )
    ):
        return None

    parameters = metadata.get("parameters")
    params = cast(dict[str, object], parameters) if isinstance(parameters, dict) else {}

    if assessment is None:
        if assume_current is None:
            assessment = assess_accessibility_provenance(
                directory,
                configuration,
                metadata=metadata,
                current_checksums=current_checksums,
                study_area_id=study_area_id,
            )
        else:
            schema = fingerprint_schema_from_metadata(metadata)
            status: ResultFingerprintStatus = "unavailable"
            if assume_current and schema == "accessibility-result-v2":
                status = "verified"
            assessment = AccessibilityProvenanceAssessment(
                assume_current,
                "" if assume_current else "Persisted accessibility output is not current.",
                schema,
                status,
            )
    if not assessment.is_current:
        return None

    metadata_categories = _string_tuple(params.get("effective_facility_categories"))
    if metadata_categories is None:
        metadata_categories = _string_tuple(params.get("facility_types"))
    summary_categories = _string_tuple(summary.get("facility_categories"))
    if (
        metadata_categories is not None
        and summary_categories is not None
        and metadata_categories != summary_categories
    ):
        return None
    categories = metadata_categories or summary_categories or ()

    total_valid_population = _finite_number(summary.get("total_valid_population"))
    raw_coverage = summary.get("coverage")
    if not isinstance(raw_coverage, list):
        return None
    coverage: list[AccessibilityThresholdEvidence] = []
    for raw_row in raw_coverage:
        if not isinstance(raw_row, dict):
            return None
        row = _threshold_row(cast(dict[str, object], raw_row), total_valid_population)
        if row is None:
            return None
        coverage.append(row)
    if not coverage:
        return None

    raw_facility_count = summary.get("selected_mapped_facility_count")
    included_facility_count = _positive_integer(raw_facility_count)
    raw_year = params.get("population_reference_year")
    population_reference_year = _positive_integer(summary.get("population_reference_year"))
    if population_reference_year is None:
        population_reference_year = _positive_integer(raw_year)
    travel_mode = params.get("travel_mode")
    travel_mode_text = (
        travel_mode if isinstance(travel_mode, str) and travel_mode else None
    )
    connector_speed = _finite_number(params.get("connector_speed_mps"))
    configuration_fingerprint = params.get("configuration_fingerprint")
    if not isinstance(configuration_fingerprint, str):
        configuration_fingerprint = metadata.get("configuration_fingerprint")
    result_fingerprint = params.get("result_fingerprint")
    if not isinstance(result_fingerprint, str):
        result_fingerprint = metadata.get("result_fingerprint")
    dataset_fingerprint = metadata.get("dataset_fingerprint")
    if not isinstance(dataset_fingerprint, str):
        dataset_fingerprint = summary.get("dataset_fingerprint")
    dataset_fingerprint_text = (
        dataset_fingerprint if isinstance(dataset_fingerprint, str) else None
    )
    raw_limitations = summary.get("limitations", metadata.get("limitations", []))
    limitations = (
        tuple(str(item) for item in raw_limitations if isinstance(item, str))
        if isinstance(raw_limitations, list)
        else ()
    )
    dataset_id, dataset_label = _population_dataset(study_area_id)
    area_name = area.administrative_region or area.country_name

    return AccessibilityEvidence(
        study_area_id=study_area_id,
        study_area_name=area_name,
        analysis_id=analysis_id,
        created_at=metadata_time,
        algorithm_version=metadata_algorithm,
        facility_categories=categories,
        included_facility_count=included_facility_count,
        travel_mode=travel_mode_text,
        connector_speed_mps=connector_speed,
        population_dataset_label=dataset_label,
        population_dataset_id=dataset_id,
        population_reference_year=population_reference_year,
        total_valid_population=total_valid_population,
        configuration_fingerprint=(
            configuration_fingerprint
            if isinstance(configuration_fingerprint, str)
            else None
        ),
        result_fingerprint=(
            result_fingerprint if isinstance(result_fingerprint, str) else None
        ),
        dataset_fingerprint=dataset_fingerprint_text,
        fingerprint_schema=assessment.fingerprint_schema,
        result_fingerprint_status=assessment.result_fingerprint_status,
        currentness_reason=assessment.reason,
        coverage=tuple(coverage),
        limitations=limitations,
    )
