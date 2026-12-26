"""Deterministic, explainable Health Priority Intelligence Engine."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import geopandas as gpd

from app.data_engineering.catalog import get_study_area, list_catalog
from app.data_engineering.schemas import DatasetStatus, ValidationStatus
from app.data_engineering.storage import study_area_directory
from app.domain.study_area import StudyArea
from app.geospatial.configuration import resolve_accessibility_configuration
from app.geospatial.service import accessibility_outputs_are_current
from app.health_burden.catalog import load_health_burden_catalog
from app.health_burden.schemas import (
    HealthObservation,
    ObservationStatus,
    StatisticClassification,
)
from app.health_burden.service import get_health_burden_context
from app.priority.schemas import (
    DimensionStatus,
    HealthPriorityRequest,
    HealthPriorityResult,
    PriorityDimensionResult,
    PrioritySensitivityResult,
    PrioritySensitivityScenario,
    PriorityWeights,
)

METHODOLOGY_VERSION = "healthreach-priority-v1"


def _clamp_100(value: float) -> float:
    return max(0.0, min(100.0, value))


def _assess_health_burden_dimension(
    study_area: StudyArea,
    weight: float,
    indicator_id: str | None,
    reference_max: float,
) -> tuple[PriorityDimensionResult, tuple[str, ...]]:
    """Evaluate exact study-area health-burden evidence without downscaling."""

    context = get_health_burden_context(
        study_area_id=study_area.study_area_id,
        indicator_id=indicator_id,
    )
    local_obs = [
        obs
        for obs in context.study_area_observations
        if obs.status == ObservationStatus.AVAILABLE
        and obs.validation_status.value == "valid"
        and obs.value is not None
    ]
    if not local_obs:
        reason = (
            "No validated study-area-level health-burden observation is available. "
            "Parent-region and country observations are excluded from local scoring."
        )
        return (
            PriorityDimensionResult(
                dimension_id="health_burden",
                label="Health burden",
                status=DimensionStatus.UNAVAILABLE,
                configured_weight=weight,
                direction="higher_increases_priority",
                normalization_method=(
                    f"min(100, 100 * value / {reference_max:g}) on exact study-area observations"
                ),
                geographic_level=f"ADM{study_area.administrative_level or '?'}",
                reason=reason,
            ),
            (),
        )

    # Reject mixing incompatible units/classifications unless a single indicator is selected.
    latest_year = max(obs.period.start_date.year for obs in local_obs)
    latest_obs = [obs for obs in local_obs if obs.period.start_date.year == latest_year]
    units = {obs.unit for obs in latest_obs}
    classifications = {obs.statistic_classification for obs in latest_obs}
    if len(units) > 1 or len(classifications) > 1:
        return (
            PriorityDimensionResult(
                dimension_id="health_burden",
                label="Health burden",
                status=DimensionStatus.INSUFFICIENT_DATA,
                configured_weight=weight,
                direction="higher_increases_priority",
                normalization_method="Requires homogeneous unit and classification",
                geographic_level=latest_obs[0].geographic_unit.source_geography_level,
                reason=(
                    "Multiple incompatible units or classifications exist; specify "
                    "burden_indicator_id to select a single comparable indicator."
                ),
            ),
            (),
        )

    # Sum compatible case_count indicators for the latest period, or use the single rate.
    catalog = load_health_burden_catalog()
    indicators = {item.indicator_id: item for item in catalog.indicators}
    unit = next(iter(units))
    classification = next(iter(classifications))
    chosen_obs: list[HealthObservation] = latest_obs
    if len(chosen_obs) > 1 and any(
        indicators.get(o.indicator_id) is not None
        and indicators[o.indicator_id].measure_type.value != "case_count"
        for o in chosen_obs
    ):
        return (
            PriorityDimensionResult(
                dimension_id="health_burden",
                label="Health burden",
                status=DimensionStatus.INSUFFICIENT_DATA,
                configured_weight=weight,
                direction="higher_increases_priority",
                normalization_method="Rates/proportions cannot be summed across indicators",
                geographic_level=chosen_obs[0].geographic_unit.source_geography_level,
                reason=(
                    "Multiple non-additive rate/proportion indicators found; specify "
                    "burden_indicator_id."
                ),
            ),
            (),
        )

    raw_total = sum(float(obs.value) for obs in chosen_obs if obs.value is not None)
    normalized = _clamp_100(100.0 * raw_total / reference_max)
    sources = tuple(
        sorted(
            {
                obs.source_table_reference or obs.source_dataset_id
                for obs in chosen_obs
            }
        )
    )
    obs_ids = tuple(obs.observation_id for obs in chosen_obs)
    return (
        PriorityDimensionResult(
            dimension_id="health_burden",
            label="Health burden",
            status=DimensionStatus.AVAILABLE,
            raw_value=raw_total,
            raw_unit=f"{unit} ({latest_year})",
            normalized_score=normalized,
            configured_weight=weight,
            direction="higher_increases_priority",
            normalization_method=(
                f"min(100, 100 * value / {reference_max:g}); configurable methodological scale"
            ),
            statistic_classification=classification,
            geographic_level=chosen_obs[0].geographic_unit.source_geography_level,
            source_references=sources,
            uncertainty_note=(
                "Sum of DELM notified case counts; passive surveillance under-reporting "
                "and population denominator differences are not adjusted."
                if len(chosen_obs) > 1
                else (
                    f"Single indicator ({chosen_obs[0].indicator_id}); "
                    + (
                        f"UI [{chosen_obs[0].uncertainty.lower}–{chosen_obs[0].uncertainty.upper}]"
                        if chosen_obs[0].uncertainty
                        else "no numeric uncertainty bounds in source."
                    )
                )
            ),
        ),
        obs_ids,
    )


def _load_current_accessibility(
    study_area: StudyArea,
    directory: Path,
) -> tuple[DimensionStatus, dict[str, Any] | None, dict[str, Any] | None, str | None]:
    summary_path = directory / "accessibility-summary.json"
    metadata_path = directory / "accessibility-analysis.json"
    if not summary_path.is_file() or not metadata_path.is_file():
        return (
            DimensionStatus.UNAVAILABLE,
            None,
            None,
            "Persisted accessibility outputs are unavailable for this study area.",
        )
    try:
        config = resolve_accessibility_configuration(study_area)
        is_current = accessibility_outputs_are_current(directory, config)
    except (OSError, ValueError, RuntimeError):
        is_current = False
    if is_current is not True:
        return (
            DimensionStatus.STALE,
            None,
            None,
            "Persisted accessibility outputs are stale relative to current sources or config.",
        )
    try:
        summary = json.loads(summary_path.read_text(encoding="utf-8"))
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return (
            DimensionStatus.UNAVAILABLE,
            None,
            None,
            "Persisted accessibility JSON artifacts could not be read.",
        )
    if not isinstance(summary, dict) or not isinstance(metadata, dict):
        return (
            DimensionStatus.UNAVAILABLE,
            None,
            None,
            "Persisted accessibility artifacts have an invalid format.",
        )
    if (
        summary.get("analysis_id") != metadata.get("analysis_id")
        or (
            summary.get("study_area_id") is not None
            and summary.get("study_area_id") != study_area.study_area_id
        )
        or (
            summary.get("algorithm_version") is not None
            and summary.get("algorithm_version") != metadata.get("algorithm_version")
        )
    ):
        return (
            DimensionStatus.UNAVAILABLE,
            None,
            None,
            "Persisted accessibility summary and metadata do not describe the same analysis.",
        )
    return DimensionStatus.AVAILABLE, summary, metadata, None


def _assess_accessibility_and_exposure(
    study_area: StudyArea,
    directory: Path,
    threshold_minutes: int,
    exposure_weight: float,
    access_weight: float,
    exposure_reference_population: float,
) -> tuple[PriorityDimensionResult, PriorityDimensionResult]:
    """Derive population exposure and accessibility gap from current persisted outputs."""

    status, summary, metadata, issue = _load_current_accessibility(study_area, directory)
    geo_level = f"ADM{study_area.administrative_level or '?'}"
    if status != DimensionStatus.AVAILABLE or summary is None or metadata is None:
        exp_dim = PriorityDimensionResult(
            dimension_id="population_exposure",
            label="Population exposure",
            status=status,
            configured_weight=exposure_weight,
            direction="higher_increases_priority",
            normalization_method=(
                f"min(100, 100 * exposed_population / {exposure_reference_population:g})"
            ),
            geographic_level=geo_level,
            reason=issue,
        )
        acc_dim = PriorityDimensionResult(
            dimension_id="accessibility_gap",
            label="Accessibility gap",
            status=status,
            configured_weight=access_weight,
            direction="higher_increases_priority",
            normalization_method="100 - modeled coverage percent at threshold",
            geographic_level=geo_level,
            reason=issue,
        )
        return exp_dim, acc_dim

    coverage_rows = summary.get("coverage")
    matching_row = (
        next(
            (
                row
                for row in coverage_rows
                if isinstance(row, dict) and row.get("threshold_min") == threshold_minutes
            ),
            None,
        )
        if isinstance(coverage_rows, list)
        else None
    )
    if matching_row is None:
        msg = (
            f"Requested threshold {threshold_minutes} min is not present in persisted "
            "accessibility coverage rows."
        )
        return (
            PriorityDimensionResult(
                dimension_id="population_exposure",
                label="Population exposure",
                status=DimensionStatus.INSUFFICIENT_DATA,
                configured_weight=exposure_weight,
                direction="higher_increases_priority",
                normalization_method="Requires matching threshold row",
                geographic_level=geo_level,
                reason=msg,
            ),
            PriorityDimensionResult(
                dimension_id="accessibility_gap",
                label="Accessibility gap",
                status=DimensionStatus.INSUFFICIENT_DATA,
                configured_weight=access_weight,
                direction="higher_increases_priority",
                normalization_method="Requires matching threshold row",
                geographic_level=geo_level,
                reason=msg,
            ),
        )

    total_pop = float(matching_row.get("total_valid_population", 0.0))
    covered_pop = float(matching_row.get("covered_population", 0.0))
    coverage_pct = float(matching_row.get("coverage_percent", 0.0))
    exposed_pop = max(0.0, total_pop - covered_pop)
    exposure_score = _clamp_100(100.0 * exposed_pop / exposure_reference_population)
    gap_score = _clamp_100(100.0 - coverage_pct)
    analysis_id = str(metadata.get("analysis_id", ""))
    src_ref = (
        f"accessibility-summary.json (analysis {analysis_id[:8]}; "
        f"threshold {threshold_minutes} min)",
    )
    classification = (
        StatisticClassification.SYNTHETIC
        if metadata.get("data_classification") == "synthetic"
        else StatisticClassification.MODELED
    )
    exp_dim = PriorityDimensionResult(
        dimension_id="population_exposure",
        label="Population exposure",
        status=DimensionStatus.AVAILABLE,
        raw_value=exposed_pop,
        raw_unit=f"modeled people outside {threshold_minutes} min threshold",
        normalized_score=exposure_score,
        configured_weight=exposure_weight,
        direction="higher_increases_priority",
        normalization_method=(
            f"min(100, 100 * exposed_population / {exposure_reference_population:g})"
        ),
        statistic_classification=classification,
        geographic_level=geo_level,
        source_references=src_ref,
        uncertainty_note="Derived from modeled WorldPop/raster cell population without census.",
    )
    acc_dim = PriorityDimensionResult(
        dimension_id="accessibility_gap",
        label="Accessibility gap",
        status=DimensionStatus.AVAILABLE,
        raw_value=gap_score,
        raw_unit=f"% population not demonstrated within {threshold_minutes} min",
        normalized_score=gap_score,
        configured_weight=access_weight,
        direction="higher_increases_priority",
        normalization_method="100 - modeled coverage percent at threshold",
        statistic_classification=classification,
        geographic_level=geo_level,
        source_references=src_ref,
        uncertainty_note=(
            "Modeled driving times use road-category speed assumptions and 1.4 m/s connectors."
        ),
    )
    return exp_dim, acc_dim


def _assess_capacity_dimension(
    study_area: StudyArea,
    directory: Path,
    weight: float,
) -> PriorityDimensionResult:
    """Assess healthcare capacity strictly from verified operational/capacity data."""

    geo_level = f"ADM{study_area.administrative_level or '?'}"
    facilities_path = directory / "facilities.geojson"
    if not facilities_path.is_file():
        return PriorityDimensionResult(
            dimension_id="capacity_deficit",
            label="Healthcare capacity deficit",
            status=DimensionStatus.UNAVAILABLE,
            configured_weight=weight,
            direction="lower_capacity_increases_priority",
            normalization_method="Requires verified operational facility capacity data",
            geographic_level=geo_level,
            reason="facilities.geojson is unavailable.",
        )

    catalog_records = list_catalog(study_area.study_area_id)
    fac_record = next(
        (r for r in catalog_records if r.dataset_id.endswith("-facilities")),
        None,
    )
    if fac_record is not None and (
        fac_record.availability_status != DatasetStatus.VALIDATED
        or fac_record.validation_status != ValidationStatus.VALIDATED
    ):
        return PriorityDimensionResult(
            dimension_id="capacity_deficit",
            label="Healthcare capacity deficit",
            status=DimensionStatus.UNAVAILABLE,
            configured_weight=weight,
            direction="lower_capacity_increases_priority",
            normalization_method="Requires validated facility capacity dataset",
            geographic_level=geo_level,
            reason="Facility dataset is not marked validated in the catalog.",
        )

    try:
        frame = gpd.read_file(facilities_path)
    except (OSError, RuntimeError, ValueError):
        return PriorityDimensionResult(
            dimension_id="capacity_deficit",
            label="Healthcare capacity deficit",
            status=DimensionStatus.UNAVAILABLE,
            configured_weight=weight,
            direction="lower_capacity_increases_priority",
            normalization_method="Requires readable facility capacity data",
            geographic_level=geo_level,
            reason="facilities.geojson could not be read.",
        )

    if "capacity" not in frame.columns or frame["capacity"].dropna().empty:
        return PriorityDimensionResult(
            dimension_id="capacity_deficit",
            label="Healthcare capacity deficit",
            status=DimensionStatus.UNAVAILABLE,
            configured_weight=weight,
            direction="lower_capacity_increases_priority",
            normalization_method="Requires verified capacity/bed/staffing values",
            geographic_level=geo_level,
            source_references=("facilities.geojson (mapped locations only)",),
            reason=(
                "Mapped facility coordinates exist, but verified operational status, "
                "bed counts, and staffing capacity are unavailable. Marked unavailable "
                "rather than assuming zero capacity."
            ),
        )

    # When verified capacity values exist, compute capacity per 10,000 against WHO/planning ref.
    total_capacity = float(frame["capacity"].dropna().astype(float).sum())
    if total_capacity <= 0:
        return PriorityDimensionResult(
            dimension_id="capacity_deficit",
            label="Healthcare capacity deficit",
            status=DimensionStatus.INSUFFICIENT_DATA,
            configured_weight=weight,
            direction="lower_capacity_increases_priority",
            normalization_method="Requires positive verified capacity values",
            geographic_level=geo_level,
            reason="Recorded facility capacity values sum to zero.",
        )

    # Reference benchmark: 100 capacity units normalized inversely (illustrative scale).
    deficit_score = _clamp_100(100.0 - min(100.0, total_capacity))
    return PriorityDimensionResult(
        dimension_id="capacity_deficit",
        label="Healthcare capacity deficit",
        status=DimensionStatus.AVAILABLE,
        raw_value=total_capacity,
        raw_unit="verified capacity units",
        normalized_score=deficit_score,
        configured_weight=weight,
        direction="lower_capacity_increases_priority",
        normalization_method="max(0, 100 - min(100, total_capacity))",
        statistic_classification=StatisticClassification.OBSERVED,
        geographic_level=geo_level,
        source_references=("facilities.geojson (verified capacity column)",),
    )


def compute_health_priority(request: HealthPriorityRequest) -> HealthPriorityResult:
    """Compute an explainable, provenance-preserving Health Priority Index."""

    study_area = get_study_area(request.study_area_id)
    if study_area is None:
        raise ValueError(f"unknown study area: {request.study_area_id}")

    directory = study_area_directory(request.study_area_id)
    weights: PriorityWeights = request.weights
    burden_dim, obs_ids = _assess_health_burden_dimension(
        study_area,
        weights.health_burden,
        request.burden_indicator_id,
        request.burden_reference_max,
    )
    exp_dim, acc_dim = _assess_accessibility_and_exposure(
        study_area,
        directory,
        request.threshold_minutes,
        weights.population_exposure,
        weights.accessibility_gap,
        request.exposure_reference_population,
    )
    cap_dim = _assess_capacity_dimension(
        study_area,
        directory,
        weights.capacity_deficit,
    )

    raw_dims = (burden_dim, exp_dim, acc_dim, cap_dim)
    available_dims = [
        d
        for d in raw_dims
        if d.status == DimensionStatus.AVAILABLE and d.normalized_score is not None
    ]
    missing_dims = tuple(d.dimension_id for d in raw_dims if d.status != DimensionStatus.AVAILABLE)

    configured_weights = weights.as_dict()
    effective_weights: dict[str, float] = {d.dimension_id: 0.0 for d in raw_dims}
    final_dims: list[PriorityDimensionResult] = []
    overall_score: float | None = None
    is_complete = len(missing_dims) == 0
    is_partial = False
    reason: str | None = None

    if not available_dims:
        status_label = "Unavailable"
        reason = "No priority dimensions have valid, current inputs."
        final_dims = list(raw_dims)
    elif not is_complete and not request.allow_partial:
        status_label = "Incomplete (partial scoring disabled)"
        reason = (
            "Complete score unavailable because dimension(s) are missing or stale: "
            + ", ".join(missing_dims)
        )
        final_dims = list(raw_dims)
    else:
        available_weight_sum = sum(d.configured_weight for d in available_dims)
        if available_weight_sum <= 0:
            status_label = "Insufficient weight"
            reason = "Available dimensions have zero configured weight."
            final_dims = list(raw_dims)
        else:
            is_partial = not is_complete
            status_label = "Partial priority score" if is_partial else "Complete priority score"
            total_score = 0.0
            for d in raw_dims:
                if d.status == DimensionStatus.AVAILABLE and d.normalized_score is not None:
                    eff_w = d.configured_weight / available_weight_sum
                    contrib = eff_w * d.normalized_score
                    effective_weights[d.dimension_id] = eff_w
                    total_score += contrib
                    final_dims.append(
                        d.model_copy(
                            update={
                                "effective_weight": eff_w,
                                "weighted_contribution": contrib,
                            }
                        )
                    )
                else:
                    final_dims.append(
                        d.model_copy(update={"effective_weight": 0.0, "weighted_contribution": 0.0})
                    )
            overall_score = _clamp_100(total_score)
            if is_partial:
                reason = (
                    "Partial score computed by re-normalizing weights over available "
                    f"dimensions; missing: {', '.join(missing_dims)}."
                )

    classifications = tuple(
        sorted(
            {
                d.statistic_classification.value
                for d in final_dims
                if d.statistic_classification is not None
            }
        )
    )
    limitations = (
        "Weights and normalization scales are configurable methodological choices, "
        "not universal clinical or regulatory constants.",
        "Partial scores must not be compared directly with complete scores without "
        "accounting for missing dimensions.",
        "Mapped healthcare facilities are not assumed operational unless verified capacity exists.",
        "Regional and national health indicators are excluded from local study-area scoring.",
    )
    return HealthPriorityResult(
        study_area_id=study_area.study_area_id,
        geographic_entity=study_area.administrative_region or study_area.country_name,
        geographic_level=f"ADM{study_area.administrative_level or '?'}",
        country_iso2=study_area.iso_country_code,
        threshold_minutes=request.threshold_minutes,
        overall_score=overall_score,
        is_complete_score=is_complete and overall_score is not None,
        is_partial_score=is_partial and overall_score is not None,
        status_label=status_label,
        dimensions=tuple(final_dims),
        missing_dimensions=missing_dims,
        configured_weights=configured_weights,
        effective_weights=effective_weights,
        data_classifications=classifications,
        source_observations=obs_ids,
        methodology_version=METHODOLOGY_VERSION,
        calculated_at=datetime.now(UTC),
        limitations=limitations,
        reason=reason,
    )


def analyze_priority_sensitivity(
    request: HealthPriorityRequest,
) -> PrioritySensitivityResult:
    """Compare reproducible weighting scenarios without changing the underlying inputs."""

    baseline = compute_health_priority(request)
    alternatives = (
        (
            "Health burden emphasis",
            PriorityWeights(
                health_burden=0.45,
                population_exposure=0.15,
                accessibility_gap=0.25,
                capacity_deficit=0.15,
            ),
        ),
        (
            "Accessibility emphasis",
            PriorityWeights(
                health_burden=0.20,
                population_exposure=0.15,
                accessibility_gap=0.50,
                capacity_deficit=0.15,
            ),
        ),
        (
            "Capacity emphasis",
            PriorityWeights(
                health_burden=0.20,
                population_exposure=0.15,
                accessibility_gap=0.25,
                capacity_deficit=0.40,
            ),
        ),
    )
    scenarios: list[PrioritySensitivityScenario] = []
    for name, weights in alternatives:
        result = compute_health_priority(
            request.model_copy(update={"weights": weights})
        )
        difference = (
            result.overall_score - baseline.overall_score
            if result.overall_score is not None and baseline.overall_score is not None
            else None
        )
        scenarios.append(
            PrioritySensitivityScenario(
                name=name,
                weights=weights,
                overall_score=result.overall_score,
                is_complete_score=result.is_complete_score,
                is_partial_score=result.is_partial_score,
                score_difference=difference,
                missing_dimensions=result.missing_dimensions,
            )
        )
    return PrioritySensitivityResult(
        study_area_id=request.study_area_id,
        baseline=baseline,
        scenarios=tuple(scenarios),
        notes=(
            "Preset scenarios test methodological weight sensitivity only.",
            "Missing dimensions remain unavailable and are never converted to zero.",
            "Differences must not be interpreted as causal or outcome effects.",
        ),
    )
