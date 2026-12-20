"""Typed contracts for equity screening and population components."""

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class EquityStatus(StrEnum):
    READY = "ready"
    INSUFFICIENT_DATA = "insufficient_data"
    UNAVAILABLE = "unavailable"
    INVALID_INPUT = "invalid_input"


class PopulationComponent(StrEnum):
    REACHABLE_WITHIN_THRESHOLD = "reachable_within_threshold"
    REACHABLE_BEYOND_THRESHOLD = "reachable_beyond_threshold"
    NETWORK_UNREACHABLE = "network_unreachable"
    UNSNAPPED = "unsnapped_or_unconnected"


class ComponentPopulation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    population: float = Field(ge=0)
    percentage: float = Field(ge=0, le=100)


class EquityCellInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    cell_id: str = Field(min_length=1)
    population: float = Field(ge=0, allow_inf_nan=False)
    reachability_status: str
    travel_time_s: float | None = Field(default=None, ge=0, allow_inf_nan=False)


class ThresholdScreening(BaseModel):
    model_config = ConfigDict(extra="forbid")

    threshold_min: int = Field(gt=0)
    status: EquityStatus
    eligible_population: float = Field(ge=0)
    coverage_percent: float | None = Field(default=None, ge=0, le=100)
    priority_score: float | None = Field(default=None, ge=0, le=100)
    priority_label: str = "Population not demonstrated within modeled threshold"
    components: dict[PopulationComponent, ComponentPopulation]
    reconciliation_error: float = Field(ge=0)


class RankComparison(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: EquityStatus
    comparable_unit_count: int = Field(ge=0)
    reason: str
    spearman_rank_correlation: float | None = Field(default=None, ge=-1, le=1)
    top_priority_overlap_percent: float | None = Field(default=None, ge=0, le=100)
    population_exposure_change: float | None = None
    rank_changes: dict[str, float] = Field(default_factory=dict)
