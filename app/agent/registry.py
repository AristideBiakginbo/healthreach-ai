"""Unified deterministic tool registry extending M2 health-burden tools."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.auth.models import Permission, Principal
from app.auth.store import can_access_study_area
from app.data_engineering.catalog import get_study_area, list_catalog
from app.data_engineering.storage import study_area_directory
from app.health_burden.agent_tools import (
    HEALTH_AGENT_TOOLS,
    AgentToolSpec,
)
from app.optimization.schemas import MCLPSolution
from app.optimization.solution_storage import load_mclp_solution
from app.priority.engine import analyze_priority_sensitivity, compute_health_priority
from app.priority.schemas import (
    HealthPriorityRequest,
    HealthPriorityResult,
    PrioritySensitivityResult,
    PriorityWeights,
)


class StudyAreaDetailsResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    study_area_id: str
    country_name: str
    iso_country_code: str
    administrative_region: str | None = None
    parent_administrative_region: str | None = None
    administrative_level: int | None = None
    projected_crs: str | None = None
    travel_mode: str | None = None
    data_availability: str
    catalog_dataset_count: int
    validated_dataset_count: int


class PersistedOptimizationSolutionList(BaseModel):
    model_config = ConfigDict(extra="forbid")

    study_area_id: str
    solution_count: int
    solutions: tuple[MCLPSolution, ...] = ()
    note: str = (
        "Persisted planning solutions are hypothetical road-associated candidate sites "
        "from their recorded baseline; they are not verified operational clinics."
    )


class PriorityScenarioComparisonResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    study_area_id: str
    baseline_scenario: HealthPriorityResult
    alternative_scenario: HealthPriorityResult
    score_difference: float | None = None
    notes: tuple[str, ...] = Field(default_factory=tuple)


def tool_get_study_area_details(*, study_area_id: str) -> StudyAreaDetailsResult:
    """Retrieve configured study-area metadata and catalog readiness counts."""

    area = get_study_area(study_area_id)
    if area is None:
        raise ValueError(f"unknown study area: {study_area_id}")
    records = list_catalog(study_area_id)
    validated = sum(1 for r in records if r.validation_status.value == "validated")
    return StudyAreaDetailsResult(
        study_area_id=area.study_area_id,
        country_name=area.country_name,
        iso_country_code=area.iso_country_code,
        administrative_region=area.administrative_region,
        parent_administrative_region=area.parent_administrative_region,
        administrative_level=area.administrative_level,
        projected_crs=area.projected_crs,
        travel_mode=area.travel_mode,
        data_availability=area.data_availability.value,
        catalog_dataset_count=len(records),
        validated_dataset_count=validated,
    )


def tool_assess_health_priority(
    *,
    study_area_id: str,
    threshold_minutes: int = 30,
    burden_indicator_id: str | None = None,
    allow_partial: bool = True,
    weights: PriorityWeights | None = None,
) -> HealthPriorityResult:
    """Compute the deterministic Health Priority Index from persisted inputs."""

    request = HealthPriorityRequest(
        study_area_id=study_area_id,
        threshold_minutes=threshold_minutes,
        burden_indicator_id=burden_indicator_id,
        allow_partial=allow_partial,
        weights=weights or PriorityWeights(),
    )
    return compute_health_priority(request)


def tool_compare_priority_scenarios(
    *,
    study_area_id: str,
    threshold_minutes: int = 30,
    alternative_weights: PriorityWeights,
) -> PriorityScenarioComparisonResult:
    """Compare default Health Priority weights against an explicit alternative scenario."""

    baseline = compute_health_priority(
        HealthPriorityRequest(
            study_area_id=study_area_id,
            threshold_minutes=threshold_minutes,
            weights=PriorityWeights(),
        )
    )
    alternative = compute_health_priority(
        HealthPriorityRequest(
            study_area_id=study_area_id,
            threshold_minutes=threshold_minutes,
            weights=alternative_weights,
        )
    )
    diff = (
        alternative.overall_score - baseline.overall_score
        if alternative.overall_score is not None and baseline.overall_score is not None
        else None
    )
    return PriorityScenarioComparisonResult(
        study_area_id=study_area_id,
        baseline_scenario=baseline,
        alternative_scenario=alternative,
        score_difference=diff,
        notes=(
            "Alternative weights reflect methodological choices, not empirical validation.",
            "Missing dimensions remain unavailable in both scenarios.",
        ),
    )


def tool_analyze_priority_sensitivity(
    *,
    study_area_id: str,
    threshold_minutes: int = 30,
    burden_indicator_id: str | None = None,
    allow_partial: bool = True,
) -> PrioritySensitivityResult:
    """Compare reproducible preset weighting scenarios over the same persisted inputs."""

    return analyze_priority_sensitivity(
        HealthPriorityRequest(
            study_area_id=study_area_id,
            threshold_minutes=threshold_minutes,
            burden_indicator_id=burden_indicator_id,
            allow_partial=allow_partial,
        )
    )


def tool_list_persisted_optimization_solutions(
    *,
    study_area_id: str,
) -> PersistedOptimizationSolutionList:
    """List verified persisted MCLP solutions without running the solver or road graph."""

    if get_study_area(study_area_id) is None:
        raise ValueError(f"unknown study area: {study_area_id}")
    directory: Path = study_area_directory(study_area_id) / "optimization" / "solutions"
    if not directory.is_dir():
        return PersistedOptimizationSolutionList(
            study_area_id=study_area_id,
            solution_count=0,
        )
    solutions: list[MCLPSolution] = []
    for child in sorted(directory.iterdir()):
        if not child.is_dir() or len(child.name) != 24:
            continue
        try:
            solutions.append(load_mclp_solution(study_area_id, child.name))
        except (FileNotFoundError, OSError, ValueError):
            continue
    return PersistedOptimizationSolutionList(
        study_area_id=study_area_id,
        solution_count=len(solutions),
        solutions=tuple(solutions),
    )


@dataclass(frozen=True)
class RegisteredAgentTool:
    name: str
    description: str
    read_only: bool
    category: str
    handler: Callable[..., BaseModel]


def build_agent_tool_registry() -> dict[str, RegisteredAgentTool]:
    """Return the unified read-only deterministic tool registry for M3."""

    registry: dict[str, RegisteredAgentTool] = {}
    for name, spec in HEALTH_AGENT_TOOLS.items():
        assert isinstance(spec, AgentToolSpec)
        registry[name] = RegisteredAgentTool(
            name=spec.name,
            description=spec.description,
            read_only=spec.read_only,
            category="health_burden",
            handler=spec.handler,
        )
    registry["get_study_area_details"] = RegisteredAgentTool(
        name="get_study_area_details",
        description="Retrieve study-area metadata, CRS, travel mode, and catalog readiness.",
        read_only=True,
        category="geospatial",
        handler=tool_get_study_area_details,
    )
    registry["assess_health_priority"] = RegisteredAgentTool(
        name="assess_health_priority",
        description="Compute deterministic Health Priority Index with component provenance.",
        read_only=True,
        category="priority",
        handler=tool_assess_health_priority,
    )
    registry["compare_priority_scenarios"] = RegisteredAgentTool(
        name="compare_priority_scenarios",
        description="Compare default priority weights against an explicit alternative weighting.",
        read_only=True,
        category="priority",
        handler=tool_compare_priority_scenarios,
    )
    registry["analyze_priority_sensitivity"] = RegisteredAgentTool(
        name="analyze_priority_sensitivity",
        description="Compare preset priority weight scenarios over the same persisted inputs.",
        read_only=True,
        category="priority",
        handler=tool_analyze_priority_sensitivity,
    )
    registry["list_persisted_optimization_solutions"] = RegisteredAgentTool(
        name="list_persisted_optimization_solutions",
        description="List persisted MCLP resource-planning solutions without running solver.",
        read_only=True,
        category="resource_planning",
        handler=tool_list_persisted_optimization_solutions,
    )
    return registry


AGENT_TOOL_REGISTRY: dict[str, RegisteredAgentTool] = build_agent_tool_registry()


def dispatch_agent_tool(
    tool_name: str,
    *,
    principal: Principal,
    **kwargs: Any,
) -> BaseModel:
    """Execute one registered deterministic tool safely."""

    spec = AGENT_TOOL_REGISTRY.get(tool_name)
    if spec is None:
        raise KeyError(f"unknown agent tool: {tool_name}")
    if not principal.has_permission(Permission.USE_AGENT):
        raise PermissionError("The authenticated principal cannot use agent tools.")
    study_area_id = kwargs.get("study_area_id")
    if isinstance(study_area_id, str) and not can_access_study_area(
        principal,
        study_area_id,
    ):
        raise PermissionError("Study area access denied.")
    return spec.handler(**kwargs)
