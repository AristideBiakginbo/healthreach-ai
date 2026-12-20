"""Typed models for population, snapping, routes, and coverage."""

from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ReachabilityStatus(StrEnum):
    REACHABLE = "reachable"
    UNREACHABLE = "unreachable"
    UNSNAPPED = "unsnapped"
    OUTSIDE_THRESHOLD = "outside_threshold"
    INVALID = "invalid"


class SnappingRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_id: str
    source_type: Literal["population", "facility"]
    longitude: float
    latitude: float
    road_node: str | None = None
    snapping_distance_m: float | None = None
    status: Literal["snapped", "beyond_maximum", "invalid", "no_node"]


class PopulationDemandCell(BaseModel):
    model_config = ConfigDict(extra="forbid")

    cell_id: str
    study_area_id: str
    population: float = Field(ge=0)
    longitude: float
    latitude: float
    reference_year: int | None = None
    geometry_wkt: str


class AccessibilityResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    cell_id: str
    population: float = Field(ge=0)
    road_node: str | None = None
    snapping_distance_m: float | None = None
    nearest_facility_id: str | None = None
    network_travel_time_s: float | None = None
    connector_travel_time_s: float | None = None
    total_travel_time_s: float | None = None
    reachability_status: ReachabilityStatus


class CoverageSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    threshold_min: int
    total_valid_population: float
    covered_population: float
    outside_population: float
    unreachable_population: float
    unsnapped_population: float
    reachable_population: float
    coverage_percent: float
    weighted_mean_travel_time_s: float | None = None
    weighted_median_travel_time_s: float | None = None
    weighted_p25_travel_time_s: float | None = None
    weighted_p75_travel_time_s: float | None = None
    weighted_p90_travel_time_s: float | None = None
    interval_population: dict[str, float] = Field(default_factory=dict)
