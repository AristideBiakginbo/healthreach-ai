"""Typed contracts for the explainable Health Priority Intelligence Engine."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.health_burden.schemas import StatisticClassification


class DimensionStatus(StrEnum):
    """Availability and validity status of one priority dimension."""

    AVAILABLE = "available"
    UNAVAILABLE = "unavailable"
    INSUFFICIENT_DATA = "insufficient_data"
    STALE = "stale"


class PriorityWeights(BaseModel):
    """Configurable methodological weights for the four priority dimensions."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    health_burden: float = Field(default=0.30, ge=0.0, le=1.0, allow_inf_nan=False)
    population_exposure: float = Field(default=0.20, ge=0.0, le=1.0, allow_inf_nan=False)
    accessibility_gap: float = Field(default=0.35, ge=0.0, le=1.0, allow_inf_nan=False)
    capacity_deficit: float = Field(default=0.15, ge=0.0, le=1.0, allow_inf_nan=False)

    @model_validator(mode="after")
    def validate_positive_sum(self) -> PriorityWeights:
        total = (
            self.health_burden
            + self.population_exposure
            + self.accessibility_gap
            + self.capacity_deficit
        )
        if total <= 0:
            raise ValueError("priority weights must have a positive sum")
        return self

    def as_dict(self) -> dict[str, float]:
        return {
            "health_burden": self.health_burden,
            "population_exposure": self.population_exposure,
            "accessibility_gap": self.accessibility_gap,
            "capacity_deficit": self.capacity_deficit,
        }


class PriorityDimensionResult(BaseModel):
    """Explainable measurement, normalization, and provenance for one dimension."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    dimension_id: str
    label: str
    status: DimensionStatus
    raw_value: float | None = None
    raw_unit: str | None = None
    normalized_score: float | None = Field(default=None, ge=0.0, le=100.0)
    configured_weight: float = Field(ge=0.0, le=1.0)
    effective_weight: float | None = Field(default=None, ge=0.0, le=1.0)
    weighted_contribution: float | None = None
    direction: str
    normalization_method: str
    statistic_classification: StatisticClassification | None = None
    geographic_level: str | None = None
    source_references: tuple[str, ...] = ()
    uncertainty_note: str | None = None
    reason: str | None = None


class HealthPriorityRequest(BaseModel):
    """Parameters for computing an explainable Health Priority Index."""

    model_config = ConfigDict(extra="forbid")

    study_area_id: str = Field(
        min_length=1,
        max_length=120,
        pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,119}$",
    )
    threshold_minutes: int = Field(default=30, gt=0, le=360)
    burden_indicator_id: str | None = Field(default=None, max_length=200)
    burden_reference_max: float = Field(default=1000.0, gt=0, allow_inf_nan=False)
    exposure_reference_population: float = Field(
        default=500_000.0,
        gt=0,
        allow_inf_nan=False,
    )
    allow_partial: bool = True
    weights: PriorityWeights = Field(default_factory=PriorityWeights)


class HealthPriorityResult(BaseModel):
    """Structured output of the deterministic Health Priority Engine."""

    model_config = ConfigDict(extra="forbid")

    study_area_id: str
    geographic_entity: str
    geographic_level: str
    country_iso2: str
    threshold_minutes: int
    overall_score: float | None = Field(default=None, ge=0.0, le=100.0)
    is_complete_score: bool
    is_partial_score: bool
    status_label: str
    dimensions: tuple[PriorityDimensionResult, ...]
    missing_dimensions: tuple[str, ...] = ()
    configured_weights: dict[str, float]
    effective_weights: dict[str, float]
    data_classifications: tuple[str, ...] = ()
    source_observations: tuple[str, ...] = ()
    methodology_version: str = "healthreach-priority-v1"
    calculated_at: datetime
    limitations: tuple[str, ...] = ()
    reason: str | None = None


class PrioritySensitivityScenario(BaseModel):
    """One alternative weighting result in a priority sensitivity analysis."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str = Field(min_length=1, max_length=80)
    weights: PriorityWeights
    overall_score: float | None = Field(default=None, ge=0.0, le=100.0)
    is_complete_score: bool
    is_partial_score: bool
    score_difference: float | None = None
    missing_dimensions: tuple[str, ...] = ()


class PrioritySensitivityResult(BaseModel):
    """Deterministic comparison of explicit priority weighting scenarios."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    study_area_id: str
    baseline: HealthPriorityResult
    scenarios: tuple[PrioritySensitivityScenario, ...] = ()
    notes: tuple[str, ...] = ()
