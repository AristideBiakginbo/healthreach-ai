"""Deterministic, read-only tool contracts for a future HealthReach AI planning agent.

No LLM or external model call is implemented here. Every tool delegates strictly to
validated Python services over persisted artifacts without reading raw files or
computing unsupported statistics.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.data_engineering.catalog import get_study_area
from app.data_engineering.storage import study_area_directory
from app.geospatial.configuration import resolve_accessibility_configuration
from app.geospatial.evidence import load_accessibility_evidence
from app.geospatial.service import accessibility_outputs_are_current
from app.health_burden.schemas import (
    ComparabilityResult,
    GeographyType,
    HealthBurdenContextResponse,
    HealthDataGapReport,
    HealthObservation,
    IndicatorListResponse,
    ObservationSummaryResponse,
    ServiceAvailability,
    SourceDataset,
    TemporalTrendResponse,
)
from app.health_burden.service import (
    analyze_health_burden_trend,
    check_observations_comparable,
    get_health_burden_context,
    get_health_burden_observations,
    list_available_health_indicators,
    report_health_data_gaps,
    summarize_health_burden_observation,
)


class PersistedAccessibilitySummaryResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: ServiceAvailability
    study_area_id: str
    analysis_id: str | None = None
    created_at: str | None = None
    algorithm_version: str | None = None
    data_classification: str | None = None
    demand_cell_count: int | None = None
    total_valid_population: float | None = None
    selected_mapped_facility_count: int | None = None
    facility_categories: tuple[str, ...] = ()
    travel_mode: str | None = None
    connector_speed_mps: float | None = None
    population_reference_year: int | None = None
    population_dataset: str | None = None
    configuration_fingerprint: str | None = None
    result_fingerprint: str | None = None
    fingerprint_schema: str | None = None
    result_fingerprint_status: str | None = None
    coverage: list[dict[str, object]] = Field(default_factory=list)
    limitations: tuple[str, ...] = ()
    reason: str | None = None


class CombinedBurdenAccessibilityResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: ServiceAvailability
    study_area_id: str
    accessibility: PersistedAccessibilitySummaryResult
    health_burden: HealthBurdenContextResponse
    integration_notes: tuple[str, ...] = ()
    reason: str | None = None


class ProvenanceUncertaintyExplanation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: ServiceAvailability
    observation_id: str | None = None
    indicator_id: str
    geographic_entity: str | None = None
    geographic_level: str | None = None
    period_label: str | None = None
    statistic_classification: str | None = None
    value: float | None = None
    unit: str | None = None
    numerator_semantics: str | None = None
    denominator_semantics: str | None = None
    denominator_reference: str | None = None
    sample_size: int | None = None
    confidence_level: float | None = None
    uncertainty_summary: str | None = None
    source_table_reference: str | None = None
    source_vintage: str | None = None
    source_provenance: tuple[SourceDataset, ...] = ()
    limitations: tuple[str, ...] = ()
    reason: str | None = None


def tool_list_health_indicators(
    *,
    study_area_id: str | None = None,
    country_iso2: str | None = None,
) -> IndicatorListResponse:
    """List catalogued health indicators and persisted availability."""

    return list_available_health_indicators(
        study_area_id=study_area_id,
        country_iso2=country_iso2,
    )


def tool_get_health_observations_by_level(
    *,
    study_area_id: str,
    indicator_id: str | None = None,
    condition_id: str | None = None,
    start_year: int | None = None,
    end_year: int | None = None,
) -> HealthBurdenContextResponse:
    """Retrieve observations strictly partitioned into study-area, region, and country."""

    return get_health_burden_context(
        study_area_id=study_area_id,
        indicator_id=indicator_id,
        condition_id=condition_id,
        start_year=start_year,
        end_year=end_year,
    )


def tool_summarize_health_observation(
    *,
    study_area_id: str | None = None,
    country_iso2: str | None = None,
    indicator_id: str,
    geographic_code: str | None = None,
    geography_type: GeographyType | None = None,
    year: int,
) -> ObservationSummaryResponse:
    """Return one exact persisted observation without averaging or interpolating."""

    return summarize_health_burden_observation(
        study_area_id=study_area_id,
        country_iso2=country_iso2,
        indicator_id=indicator_id,
        geographic_code=geographic_code,
        geography_type=geography_type,
        year=year,
    )


def tool_report_health_data_gaps(
    *,
    study_area_id: str | None = None,
    country_iso2: str | None = None,
    indicator_id: str,
    geographic_code: str | None = None,
    geography_type: GeographyType | None = None,
    start_year: int,
    end_year: int,
) -> HealthDataGapReport:
    """Report missing or unavailable periods explicitly without treating them as zero."""

    return report_health_data_gaps(
        study_area_id=study_area_id,
        country_iso2=country_iso2,
        indicator_id=indicator_id,
        geographic_code=geographic_code,
        geography_type=geography_type,
        start_year=start_year,
        end_year=end_year,
    )


def tool_check_observations_comparable(
    *,
    left_observation: HealthObservation,
    right_observation: HealthObservation,
) -> ComparabilityResult:
    """Verify whether two persisted observations share compatible semantics and vintage."""

    return check_observations_comparable(left_observation, right_observation)


def tool_analyze_health_burden_trend(
    *,
    study_area_id: str | None = None,
    country_iso2: str | None = None,
    indicator_id: str,
    geographic_code: str | None = None,
    geography_type: GeographyType | None = None,
    start_year: int | None = None,
    end_year: int | None = None,
) -> TemporalTrendResponse:
    """Analyze a deterministic temporal trend only when observations are strictly comparable."""

    return analyze_health_burden_trend(
        study_area_id=study_area_id,
        country_iso2=country_iso2,
        indicator_id=indicator_id,
        geographic_code=geographic_code,
        geography_type=geography_type,
        start_year=start_year,
        end_year=end_year,
    )


def tool_get_persisted_accessibility_summary(
    *,
    study_area_id: str,
) -> PersistedAccessibilitySummaryResult:
    """Read current persisted accessibility summary without loading the road graph."""

    area = get_study_area(study_area_id)
    if area is None:
        raise ValueError(f"unknown study area: {study_area_id}")
    directory = study_area_directory(study_area_id)
    summary_path = directory / "accessibility-summary.json"
    metadata_path = directory / "accessibility-analysis.json"
    if not summary_path.is_file() or not metadata_path.is_file():
        return PersistedAccessibilitySummaryResult(
            status=ServiceAvailability.UNAVAILABLE,
            study_area_id=study_area_id,
            reason="No persisted accessibility summary exists for this study area.",
        )

    try:
        config = resolve_accessibility_configuration(area)
        is_current = accessibility_outputs_are_current(directory, config)
    except (OSError, ValueError, RuntimeError):
        is_current = False
    if is_current is not True:
        return PersistedAccessibilitySummaryResult(
            status=ServiceAvailability.INSUFFICIENT_DATA,
            study_area_id=study_area_id,
            reason="Persisted accessibility output is stale relative to source data or config.",
        )

    try:
        summary = json.loads(summary_path.read_text(encoding="utf-8"))
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return PersistedAccessibilitySummaryResult(
            status=ServiceAvailability.UNAVAILABLE,
            study_area_id=study_area_id,
            reason="Persisted accessibility JSON artifacts could not be read.",
        )
    if (
        summary.get("analysis_id") != metadata.get("analysis_id")
        or (
            summary.get("study_area_id") is not None
            and summary.get("study_area_id") != study_area_id
        )
        or (
            summary.get("algorithm_version") is not None
            and summary.get("algorithm_version") != metadata.get("algorithm_version")
        )
    ):
        return PersistedAccessibilitySummaryResult(
            status=ServiceAvailability.INSUFFICIENT_DATA,
            study_area_id=study_area_id,
            reason=(
                "Persisted accessibility summary and metadata do not describe the same analysis."
            ),
        )

    evidence = load_accessibility_evidence(
        study_area_id,
        metadata=metadata,
        summary=summary,
        configuration=config,
        assume_current=True,
    )
    coverage_raw = summary.get("coverage")
    coverage = (
        [dict(item) for item in coverage_raw if isinstance(item, dict)]
        if isinstance(coverage_raw, list)
        else []
    )
    if evidence is not None:
        for item in coverage:
            raw_threshold = item.get("threshold_min")
            if type(raw_threshold) is int:
                threshold_row = evidence.row_for(raw_threshold)
                if threshold_row is not None:
                    item["population_outside_threshold"] = (
                        threshold_row.population_outside_threshold
                    )
    limitations_raw = summary.get("limitations")
    limitations = (
        tuple(str(item) for item in limitations_raw)
        if isinstance(limitations_raw, list)
        else ()
    )
    return PersistedAccessibilitySummaryResult(
        status=ServiceAvailability.AVAILABLE,
        study_area_id=study_area_id,
        analysis_id=str(metadata.get("analysis_id")) if metadata.get("analysis_id") else None,
        created_at=str(metadata.get("created_at")) if metadata.get("created_at") else None,
        algorithm_version=(
            str(metadata.get("algorithm_version"))
            if metadata.get("algorithm_version")
            else None
        ),
        data_classification=(
            str(metadata.get("data_classification"))
            if metadata.get("data_classification")
            else None
        ),
        demand_cell_count=(
            int(summary["demand_cell_count"])
            if isinstance(summary.get("demand_cell_count"), int)
            else None
        ),
        total_valid_population=(
            float(summary["total_valid_population"])
            if isinstance(summary.get("total_valid_population"), (int, float))
            else None
        ),
        selected_mapped_facility_count=(
            int(summary["selected_mapped_facility_count"])
            if isinstance(summary.get("selected_mapped_facility_count"), int)
            else None
        ),
        facility_categories=evidence.facility_categories if evidence is not None else (),
        travel_mode=evidence.travel_mode if evidence is not None else None,
        connector_speed_mps=(
            evidence.connector_speed_mps if evidence is not None else None
        ),
        population_reference_year=(
            evidence.population_reference_year if evidence is not None else None
        ),
        population_dataset=(
            evidence.population_dataset_label if evidence is not None else None
        ),
        configuration_fingerprint=(
            evidence.configuration_fingerprint if evidence is not None else None
        ),
        result_fingerprint=(
            evidence.result_fingerprint if evidence is not None else None
        ),
        fingerprint_schema=(
            evidence.fingerprint_schema if evidence is not None else None
        ),
        result_fingerprint_status=(
            evidence.result_fingerprint_status if evidence is not None else None
        ),
        coverage=coverage,
        limitations=limitations,
    )


def tool_combine_health_burden_and_accessibility(
    *,
    study_area_id: str,
    indicator_id: str | None = None,
) -> CombinedBurdenAccessibilityResult:
    """Pair persisted study-area accessibility with context-separated health burden."""

    accessibility = tool_get_persisted_accessibility_summary(study_area_id=study_area_id)
    burden = get_health_burden_context(
        study_area_id=study_area_id,
        indicator_id=indicator_id,
    )
    notes = (
        "Accessibility metrics describe modeled driving travel time to mapped facilities "
        "for the study area.",
        "Health burden observations are partitioned strictly into study-area, "
        "parent-region, and country levels; regional/national rates are never downscaled.",
        "Combining accessibility and burden context does not establish causal impact "
        "or clinical service adequacy.",
    )
    if (
        accessibility.status == ServiceAvailability.AVAILABLE
        and burden.status == ServiceAvailability.AVAILABLE
    ):
        status = ServiceAvailability.AVAILABLE
        reason = None
    elif (
        accessibility.status == ServiceAvailability.UNAVAILABLE
        and burden.status == ServiceAvailability.UNAVAILABLE
    ):
        status = ServiceAvailability.UNAVAILABLE
        reason = "Neither current accessibility nor health-burden observations are available."
    else:
        status = ServiceAvailability.INSUFFICIENT_DATA
        reason = (
            "One of accessibility or health-burden data is unavailable or stale; "
            "partial context is returned without fabricating missing values."
        )
    return CombinedBurdenAccessibilityResult(
        status=status,
        study_area_id=study_area_id,
        accessibility=accessibility,
        health_burden=burden,
        integration_notes=notes,
        reason=reason,
    )


def tool_explain_provenance_and_uncertainty(
    *,
    study_area_id: str | None = None,
    country_iso2: str | None = None,
    indicator_id: str,
    geographic_code: str | None = None,
    geography_type: GeographyType | None = None,
    year: int,
) -> ProvenanceUncertaintyExplanation:
    """Return structured provenance, classification, denominator, and uncertainty metadata."""

    summary = summarize_health_burden_observation(
        study_area_id=study_area_id,
        country_iso2=country_iso2,
        indicator_id=indicator_id,
        geographic_code=geographic_code,
        geography_type=geography_type,
        year=year,
    )
    if summary.status != ServiceAvailability.AVAILABLE or summary.observation is None:
        return ProvenanceUncertaintyExplanation(
            status=summary.status,
            indicator_id=indicator_id,
            source_provenance=summary.source_provenance,
            reason=summary.reason,
        )

    obs = summary.observation
    if obs.uncertainty is not None:
        uncertainty_text = (
            f"{obs.uncertainty.lower}–{obs.uncertainty.upper} ({obs.uncertainty.meaning})"
        )
    elif obs.sample_size is not None:
        uncertainty_text = (
            f"Survey sample size n={obs.sample_size}; interval bounds not published in source."
        )
    else:
        uncertainty_text = "No numeric uncertainty interval published by source."

    return ProvenanceUncertaintyExplanation(
        status=ServiceAvailability.AVAILABLE,
        observation_id=obs.observation_id,
        indicator_id=obs.indicator_id,
        geographic_entity=obs.geographic_unit.name,
        geographic_level=obs.geographic_unit.source_geography_level,
        period_label=obs.period.label,
        statistic_classification=obs.statistic_classification.value,
        value=obs.value,
        unit=obs.unit,
        numerator_semantics=obs.numerator_semantics,
        denominator_semantics=obs.denominator_semantics,
        denominator_reference=obs.denominator_reference,
        sample_size=obs.sample_size,
        confidence_level=obs.confidence_level,
        uncertainty_summary=uncertainty_text,
        source_table_reference=obs.source_table_reference,
        source_vintage=obs.source_vintage,
        source_provenance=summary.source_provenance,
        limitations=obs.limitations,
    )


@dataclass(frozen=True)
class AgentToolSpec:
    """Declarative specification for one deterministic agent-callable service."""

    name: str
    description: str
    read_only: bool
    handler: Callable[..., BaseModel]


HEALTH_AGENT_TOOLS: dict[str, AgentToolSpec] = {
    "list_available_health_indicators": AgentToolSpec(
        name="list_available_health_indicators",
        description="List catalogued health indicators and persisted availability by scope.",
        read_only=True,
        handler=tool_list_health_indicators,
    ),
    "get_health_burden_observations_by_level": AgentToolSpec(
        name="get_health_burden_observations_by_level",
        description=(
            "Retrieve persisted health-burden observations strictly separated into "
            "study_area, parent_region, and country levels."
        ),
        read_only=True,
        handler=tool_get_health_observations_by_level,
    ),
    "get_health_burden_observations": AgentToolSpec(
        name="get_health_burden_observations",
        description="Filter persisted observations for an exact study area or country.",
        read_only=True,
        handler=get_health_burden_observations,
    ),
    "summarize_health_burden_observation": AgentToolSpec(
        name="summarize_health_burden_observation",
        description="Return one exact observation for a geography and year without averaging.",
        read_only=True,
        handler=tool_summarize_health_observation,
    ),
    "report_health_data_gaps": AgentToolSpec(
        name="report_health_data_gaps",
        description="Report missing or unavailable periods without imputing zero.",
        read_only=True,
        handler=tool_report_health_data_gaps,
    ),
    "check_observations_comparable": AgentToolSpec(
        name="check_observations_comparable",
        description="Check semantic, geographic, and vintage comparability of two observations.",
        read_only=True,
        handler=tool_check_observations_comparable,
    ),
    "analyze_health_burden_trend": AgentToolSpec(
        name="analyze_health_burden_trend",
        description="Compute a validated temporal trend when periods are strictly comparable.",
        read_only=True,
        handler=tool_analyze_health_burden_trend,
    ),
    "get_persisted_accessibility_summary": AgentToolSpec(
        name="get_persisted_accessibility_summary",
        description="Retrieve current persisted accessibility summary without loading road graph.",
        read_only=True,
        handler=tool_get_persisted_accessibility_summary,
    ),
    "combine_health_burden_and_accessibility": AgentToolSpec(
        name="combine_health_burden_and_accessibility",
        description="Combine persisted study-area accessibility with context-separated burden.",
        read_only=True,
        handler=tool_combine_health_burden_and_accessibility,
    ),
    "explain_observation_provenance_and_uncertainty": AgentToolSpec(
        name="explain_observation_provenance_and_uncertainty",
        description="Return source provenance, denominator, classification, and uncertainty.",
        read_only=True,
        handler=tool_explain_provenance_and_uncertainty,
    ),
}


def invoke_agent_tool(tool_name: str, **kwargs: Any) -> BaseModel:
    """Dispatch a deterministic read-only tool call by registered name."""

    spec = HEALTH_AGENT_TOOLS.get(tool_name)
    if spec is None:
        raise KeyError(f"unknown health agent tool: {tool_name}")
    return spec.handler(**kwargs)
