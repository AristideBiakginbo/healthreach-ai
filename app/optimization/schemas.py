"""Typed contracts for optimization inputs and artifacts."""

from enum import StrEnum
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.equity.indicators import DEFAULT_THRESHOLDS_MINUTES


class CandidateEligibility(StrEnum):
    ELIGIBLE = "eligible"
    INELIGIBLE = "ineligible"


class CandidateRoutingStatus(StrEnum):
    COMPLETE = "complete"
    UNCOMPUTED = "uncomputed"
    INELIGIBLE = "ineligible"


class CandidatePairStatus(StrEnum):
    REACHABLE = "reachable"
    UNREACHABLE = "unreachable"
    UNSNAPPED = "unsnapped"
    UNCOMPUTED = "uncomputed"
    CANDIDATE_INELIGIBLE = "candidate_ineligible"


class BaselineContract(BaseModel):
    model_config = ConfigDict(extra="forbid")

    contract_version: str
    study_area_id: str = Field(min_length=1)
    baseline_analysis_id: str = Field(min_length=1)
    baseline_label: str
    data_classification: str
    facility_types: tuple[str, ...]
    selected_mapped_facility_count: int = Field(ge=1)
    dataset_checksums: dict[str, str]
    analysis_parameters: dict[str, object]
    source_road_crs: str
    metric_crs: str
    baseline_cells_sha256: str
    source_created_at: str
    captured_at: str


class CandidateGenerationParameters(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    threshold_minutes: int = Field(gt=0)
    target_candidate_count: int = Field(gt=0)
    minimum_spacing_m: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    maximum_snap_distance_m: float = Field(gt=0, allow_inf_nan=False)
    metric_crs: str = Field(min_length=1)
    max_iterations: int = Field(default=10, ge=1, le=100)

    @model_validator(mode="after")
    def validate_supported_threshold(self) -> Self:
        if self.threshold_minutes not in DEFAULT_THRESHOLDS_MINUTES:
            raise ValueError("threshold_minutes must be one of the supported thresholds")
        return self


class CandidateRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    candidate_id: str
    candidate_set_id: str
    candidate_algorithm_version: str
    source_baseline_analysis_id: str
    anchor_cell_id: str
    anchor_longitude: float = Field(ge=-180, le=180, allow_inf_nan=False)
    anchor_latitude: float = Field(ge=-90, le=90, allow_inf_nan=False)
    longitude: float = Field(ge=-180, le=180, allow_inf_nan=False)
    latitude: float = Field(ge=-90, le=90, allow_inf_nan=False)
    graph_node_id: str | None = None
    graph_node_longitude: float | None = Field(
        default=None,
        ge=-180,
        le=180,
        allow_inf_nan=False,
    )
    graph_node_latitude: float | None = Field(
        default=None,
        ge=-90,
        le=90,
        allow_inf_nan=False,
    )
    snap_distance_m: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    snapping_status: Literal["snapped", "beyond_maximum", "invalid", "no_node"]
    support_population: float = Field(ge=0, allow_inf_nan=False)
    supporting_demand_cell_count: int = Field(ge=1)
    threshold_minutes: int = Field(gt=0)
    requested_candidate_count: int = Field(gt=0)
    minimum_spacing_m: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    maximum_snap_distance_m: float = Field(gt=0, allow_inf_nan=False)
    max_iterations: int = Field(ge=1, le=100)
    candidate_crs: str = "EPSG:4326"
    metric_crs: str
    network_component_id: str | None = None
    eligibility_status: CandidateEligibility
    ineligibility_reason: str | None = None
    duplicate_of_candidate_id: str | None = None

    @model_validator(mode="after")
    def validate_candidate_site(self) -> Self:
        if self.eligibility_status == CandidateEligibility.ELIGIBLE:
            if (
                self.graph_node_id is None
                or self.graph_node_longitude is None
                or self.graph_node_latitude is None
                or self.snap_distance_m is None
                or self.snapping_status != "snapped"
            ):
                raise ValueError("Eligible candidate requires a snapped road node")
            if (
                self.longitude != self.graph_node_longitude
                or self.latitude != self.graph_node_latitude
                or self.ineligibility_reason is not None
            ):
                raise ValueError("Eligible candidate site must be located at its road node")
        elif self.ineligibility_reason is None:
            raise ValueError("Ineligible candidate requires an explicit reason")
        return self


class CandidateSupportRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    candidate_id: str
    demand_cell_id: str
    population: float = Field(gt=0, allow_inf_nan=False)


class CandidateRoutingDemand(BaseModel):
    model_config = ConfigDict(extra="forbid")

    demand_cell_id: str
    population: float = Field(gt=0, allow_inf_nan=False)
    graph_node_id: str
    snapping_distance_m: float = Field(ge=0, allow_inf_nan=False)


class CandidateRoutingRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    candidate_id: str
    demand_cell_id: str
    network_travel_time_s: float = Field(ge=0, allow_inf_nan=False)
    candidate_connector_travel_time_s: float = Field(ge=0, allow_inf_nan=False)
    demand_connector_travel_time_s: float = Field(ge=0, allow_inf_nan=False)
    total_travel_time_s: float = Field(ge=0, allow_inf_nan=False)
    reachability_status: CandidatePairStatus


class CandidateRoutingCompletion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    candidate_id: str
    status: CandidateRoutingStatus
    demand_cell_count: int = Field(ge=0)
    reachable_pair_count: int = Field(ge=0)
    unreachable_pair_count: int = Field(ge=0)

    @model_validator(mode="after")
    def reconcile_counts(self) -> Self:
        if self.status == CandidateRoutingStatus.COMPLETE:
            if self.reachable_pair_count + self.unreachable_pair_count != self.demand_cell_count:
                raise ValueError("Completed routing pair counts must reconcile")
        elif self.reachable_pair_count or self.unreachable_pair_count:
            raise ValueError("Incomplete routing cannot report computed pairs")
        return self


class SelectedOptimizationSite(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    candidate_id: str = Field(min_length=1)
    longitude: float = Field(ge=-180, le=180, allow_inf_nan=False)
    latitude: float = Field(ge=-90, le=90, allow_inf_nan=False)


class MCLPSolution(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    solution_id: str = Field(pattern=r"^[0-9a-f]{24}$")
    baseline_id: str = Field(min_length=1)
    candidate_set_id: str = Field(pattern=r"^[0-9a-f]{24}$")
    routing_relation_id: str = Field(pattern=r"^[0-9a-f]{24}$")
    p: int = Field(gt=0)
    selected_site_count: int = Field(ge=0)
    selected_candidate_ids: tuple[str, ...]
    selected_sites: tuple[SelectedOptimizationSite, ...]
    threshold_seconds: float = Field(ge=0, allow_inf_nan=False)
    solver_status: Literal["optimal"] = "optimal"
    solver_status_code: int = 0
    solver_status_message: str
    objective_value: float = Field(ge=0, allow_inf_nan=False)
    baseline_modeled_population: float = Field(ge=0, allow_inf_nan=False)
    baseline_covered_population: float = Field(ge=0, allow_inf_nan=False)
    newly_covered_population: float = Field(ge=0, allow_inf_nan=False)
    total_covered_population_after_optimization: float = Field(
        ge=0,
        allow_inf_nan=False,
    )
    baseline_coverage_percent_of_modeled_population: float = Field(
        ge=0,
        le=100,
        allow_inf_nan=False,
    )
    newly_covered_percent_of_modeled_population: float = Field(
        ge=0,
        le=100,
        allow_inf_nan=False,
    )
    total_coverage_percent_of_modeled_population: float = Field(
        ge=0,
        le=100,
        allow_inf_nan=False,
    )
    coverage_gain_percentage_points: float = Field(ge=0, allow_inf_nan=False)
    coverage_gain_percent_of_baseline_covered_population: float | None = Field(
        ge=0,
        allow_inf_nan=False,
    )
    solver_name: Literal["scipy.optimize.milp"] = "scipy.optimize.milp"
    solver_backend: Literal["HiGHS"] = "HiGHS"
    scipy_version: str
    python_version: str
    algorithm_version: str
    input_checksums: dict[str, str]
    source_dataset_checksums: dict[str, str]
    candidate_sites_are_hypothetical: Literal[True] = True
    feasibility_note: str

    @model_validator(mode="after")
    def reconcile_solution(self) -> Self:
        required_checksums = {
            "baseline_cells_sha256",
            "candidate_set_sha256",
            "routing_relation_sha256",
        }
        all_checksums = [*self.input_checksums.values(), *self.source_dataset_checksums.values()]
        if (
            set(self.input_checksums) != required_checksums
            or any(
                len(checksum) != 64
                or any(character not in "0123456789abcdef" for character in checksum)
                for checksum in all_checksums
            )
        ):
            raise ValueError("MCLP input provenance must contain SHA-256 checksums")
        if (
            self.selected_site_count != len(self.selected_candidate_ids)
            or self.selected_site_count != len(self.selected_sites)
            or len(set(self.selected_candidate_ids)) != self.selected_site_count
            or set(self.selected_candidate_ids)
            != {site.candidate_id for site in self.selected_sites}
        ):
            raise ValueError("Selected candidate IDs and site coordinates do not reconcile")
        if self.selected_site_count > self.p:
            raise ValueError("Selected site count exceeds p")
        if self.objective_value != self.newly_covered_population:
            raise ValueError("Solver objective does not match newly covered population")
        if (
            self.total_covered_population_after_optimization
            != self.baseline_covered_population + self.newly_covered_population
        ):
            raise ValueError("Total covered population does not reconcile")
        if (
            self.coverage_gain_percent_of_baseline_covered_population is not None
            and self.baseline_covered_population == 0
        ):
            raise ValueError("Relative coverage gain requires positive baseline coverage")
        return self
