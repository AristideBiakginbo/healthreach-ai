"""Typed API response models."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt, field_validator

from app.optimization.schemas import MCLPSolution, SelectedOptimizationSite


class HealthResponse(BaseModel):
    """Liveness response; this does not assert external dependencies are ready."""

    status: Literal["ok"] = "ok"
    service: str


class OptimizationScenarioRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    study_area_id: str = Field(
        min_length=1,
        max_length=120,
        pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,119}$",
    )
    baseline_id: str = Field(
        min_length=1,
        max_length=120,
        pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,119}$",
    )
    candidate_set_id: str = Field(pattern=r"^[0-9a-f]{24}$")
    routing_relation_id: str = Field(pattern=r"^[0-9a-f]{24}$")
    p: StrictInt = Field(gt=0)
    threshold_seconds: float = Field(ge=0, allow_inf_nan=False)

    @field_validator("threshold_seconds", mode="before")
    @classmethod
    def threshold_must_be_numeric(cls, value: object) -> object:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError("threshold_seconds must be a finite number")
        return value


class OptimizationScenarioValidationResponse(BaseModel):
    status: Literal["valid"] = "valid"
    study_area_id: str
    baseline_id: str
    candidate_set_id: str
    routing_relation_id: str
    p: int
    threshold_seconds: float
    candidate_count: int
    eligible_candidate_count: int
    routing_demand_count: int
    minimum_compatible_threshold_seconds: float


class OptimizationExecutionResponse(BaseModel):
    status: Literal["completed"] = "completed"
    solution_id: str
    baseline_id: str
    candidate_set_id: str
    routing_relation_id: str
    selected_candidate_ids: tuple[str, ...]
    selected_sites: tuple[SelectedOptimizationSite, ...]
    selected_site_count: int
    p: int
    threshold_seconds: float
    solver_status: str
    objective_value: float
    baseline_modeled_population: float
    baseline_covered_population: float
    newly_covered_population: float
    total_covered_population_after_optimization: float
    baseline_coverage_percent_of_modeled_population: float
    newly_covered_percent_of_modeled_population: float
    total_coverage_percent_of_modeled_population: float
    coverage_gain_percentage_points: float

    @classmethod
    def from_solution(cls, solution: MCLPSolution) -> "OptimizationExecutionResponse":
        return cls(
            solution_id=solution.solution_id,
            baseline_id=solution.baseline_id,
            candidate_set_id=solution.candidate_set_id,
            routing_relation_id=solution.routing_relation_id,
            selected_candidate_ids=solution.selected_candidate_ids,
            selected_sites=solution.selected_sites,
            selected_site_count=solution.selected_site_count,
            p=solution.p,
            threshold_seconds=solution.threshold_seconds,
            solver_status=solution.solver_status,
            objective_value=solution.objective_value,
            baseline_modeled_population=solution.baseline_modeled_population,
            baseline_covered_population=solution.baseline_covered_population,
            newly_covered_population=solution.newly_covered_population,
            total_covered_population_after_optimization=(
                solution.total_covered_population_after_optimization
            ),
            baseline_coverage_percent_of_modeled_population=(
                solution.baseline_coverage_percent_of_modeled_population
            ),
            newly_covered_percent_of_modeled_population=(
                solution.newly_covered_percent_of_modeled_population
            ),
            total_coverage_percent_of_modeled_population=(
                solution.total_coverage_percent_of_modeled_population
            ),
            coverage_gain_percentage_points=solution.coverage_gain_percentage_points,
        )


class OptimizationStudyAreaMetadata(BaseModel):
    study_area_id: str
    country_name: str
    iso_country_code: str
    administrative_region: str | None = None
    administrative_level: int | None = None
    projected_crs: str | None = None
    data_availability: str


class OptimizationRoutingMetadata(BaseModel):
    routing_relation_id: str
    compatible: bool
    incompatibility_reason: str | None = None
    algorithm_version: str | None = None
    connector_speed_mps: float | None = None
    demand_cell_count: int | None = None
    reachable_pair_count: int | None = None
    candidate_count: int | None = None
    eligible_candidate_count: int | None = None
    completed_candidate_count: int | None = None
    uncomputed_candidate_count: int | None = None
    ineligible_candidate_count: int | None = None


class OptimizationCandidateSetMetadata(BaseModel):
    candidate_set_id: str
    compatible: bool
    incompatibility_reason: str | None = None
    threshold_minutes: int | None = None
    minimum_compatible_threshold_seconds: float | None = None
    requested_candidate_count: int | None = None
    candidate_count: int | None = None
    eligible_candidate_count: int | None = None
    maximum_snap_distance_m: float | None = None
    minimum_spacing_m: float | None = None
    metric_crs: str | None = None
    routing_relations: list[OptimizationRoutingMetadata] = Field(default_factory=list)


class OptimizationBaselineMetadata(BaseModel):
    baseline_id: str
    compatible: bool
    incompatibility_reason: str | None = None
    baseline_label: str | None = None
    data_classification: str | None = None
    facility_types: list[str] = Field(default_factory=list)
    selected_mapped_facility_count: int | None = None
    source_created_at: str | None = None
    captured_at: str | None = None
    source_road_crs: str | None = None
    metric_crs: str | None = None
    dataset_checksums: dict[str, str] = Field(default_factory=dict)
    candidate_sets: list[OptimizationCandidateSetMetadata] = Field(default_factory=list)


class OptimizationInputsResponse(BaseModel):
    status: Literal["ok"] = "ok"
    study_area: OptimizationStudyAreaMetadata
    baselines: list[OptimizationBaselineMetadata] = Field(default_factory=list)
    note: str = (
        "Candidate points are hypothetical; input compatibility does not establish "
        "operational site feasibility."
    )
