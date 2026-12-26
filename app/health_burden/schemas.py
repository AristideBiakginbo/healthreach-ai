"""Typed contracts for health-burden observations and source provenance."""

from datetime import date, datetime
from enum import StrEnum
from typing import Self

import pycountry
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class GeographyType(StrEnum):
    COUNTRY = "country"
    ADMINISTRATIVE = "administrative"
    CUSTOM = "custom"


class MeasureType(StrEnum):
    CASE_COUNT = "case_count"
    DEATH_COUNT = "death_count"
    INCIDENCE_RATE = "incidence_rate"
    PREVALENCE_RATE = "prevalence_rate"
    MORTALITY_RATE = "mortality_rate"
    PROPORTION = "proportion"
    RATIO = "ratio"


class StatisticClassification(StrEnum):
    OBSERVED = "observed"
    ESTIMATED = "estimated"
    MODELED = "modeled"
    DERIVED = "derived"
    SYNTHETIC = "synthetic"


class ObservationStatus(StrEnum):
    AVAILABLE = "available"
    MISSING = "missing"
    SUPPRESSED = "suppressed"
    UNAVAILABLE = "unavailable"


class ValidationStatus(StrEnum):
    NOT_ASSESSED = "not_assessed"
    VALID = "valid"
    INVALID = "invalid"
    INSUFFICIENT_DATA = "insufficient_data"


class AvailabilityStatus(StrEnum):
    AVAILABLE = "available"
    SOURCE_IDENTIFIED = "source_identified"
    UNAVAILABLE = "unavailable"
    INSUFFICIENT_DATA = "insufficient_data"


class LicenseStatus(StrEnum):
    VERIFIED = "verified"
    REVIEW_REQUIRED = "review_required"
    RESTRICTED = "restricted"
    UNKNOWN = "unknown"


class ReportingPeriod(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    start_date: date
    end_date: date
    period_type: str = Field(min_length=1, max_length=40)
    label: str = Field(min_length=1, max_length=80)

    @model_validator(mode="after")
    def validate_order(self) -> Self:
        if self.end_date < self.start_date:
            raise ValueError("end_date must not precede start_date")
        return self


class GeographicUnit(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)

    geographic_unit_id: str = Field(min_length=1, max_length=200)
    name: str = Field(min_length=1, max_length=200)
    geography_type: GeographyType
    country_iso2: str = Field(pattern=r"^[A-Z]{2}$")
    country_iso3: str = Field(pattern=r"^[A-Z]{3}$")
    source_geography_code: str = Field(min_length=1, max_length=160)
    source_geography_code_system: str = Field(min_length=1, max_length=160)
    source_geography_level: str = Field(min_length=1, max_length=120)
    parent_geographic_unit_id: str | None = None
    boundary_reference: str | None = None
    boundary_version: str | None = None

    @field_validator("country_iso2", "country_iso3", mode="before")
    @classmethod
    def normalize_country_codes(cls, value: object) -> object:
        return value.strip().upper() if isinstance(value, str) else value

    @model_validator(mode="after")
    def validate_country_codes(self) -> Self:
        country = pycountry.countries.get(alpha_2=self.country_iso2)
        if country is None or country.alpha_3 != self.country_iso3:
            raise ValueError("country ISO2 and ISO3 identifiers must identify the same country")
        return self


class Condition(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)

    condition_id: str = Field(min_length=1, max_length=160)
    preferred_label: str = Field(min_length=1, max_length=240)
    coding_system: str | None = None
    code: str | None = None
    code_system_version: str | None = None
    synonyms: tuple[str, ...] = ()


class IndicatorDefinition(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    indicator_id: str = Field(min_length=1, max_length=200)
    source_indicator_code: str = Field(min_length=1, max_length=120)
    name: str = Field(min_length=1, max_length=240)
    condition_id: str = Field(min_length=1, max_length=160)
    measure_type: MeasureType
    unit: str = Field(min_length=1, max_length=160)
    numerator_semantics: str = Field(min_length=1, max_length=1000)
    denominator_semantics: str = Field(min_length=1, max_length=1000)
    statistic_classification: StatisticClassification
    source_dataset_id: str = Field(min_length=1, max_length=160)
    source_uncertainty_semantics: str | None = None
    supported_geography_levels: tuple[str, ...] = ()
    methodology: str = Field(min_length=1, max_length=2000)
    limitations: tuple[str, ...] = ()


class Stratum(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    dimension_name: str = Field(min_length=1, max_length=120)
    source_code: str | None = None
    label: str | None = None
    lower_bound: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    upper_bound: float | None = Field(default=None, ge=0, allow_inf_nan=False)

    @model_validator(mode="after")
    def validate_bounds(self) -> Self:
        if (
            self.lower_bound is not None
            and self.upper_bound is not None
            and self.upper_bound < self.lower_bound
        ):
            raise ValueError("upper_bound must not be less than lower_bound")
        return self


class PopulationDenominator(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    geographic_unit: GeographicUnit
    period: ReportingPeriod
    strata: tuple[Stratum, ...] = ()
    value: float = Field(gt=0, allow_inf_nan=False)
    unit: str = Field(min_length=1, max_length=160)
    source_dataset_id: str = Field(min_length=1, max_length=160)
    statistic_classification: StatisticClassification
    population_definition: str = Field(min_length=1, max_length=1000)


class UncertaintyInterval(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    lower: float = Field(ge=0, allow_inf_nan=False)
    upper: float = Field(ge=0, allow_inf_nan=False)
    meaning: str = Field(min_length=1, max_length=500)
    lower_percentile: float | None = Field(default=None, ge=0, le=100)
    upper_percentile: float | None = Field(default=None, ge=0, le=100)

    @model_validator(mode="after")
    def validate_interval(self) -> Self:
        if self.upper < self.lower:
            raise ValueError("uncertainty upper bound must not be below lower bound")
        if (
            self.lower_percentile is not None
            and self.upper_percentile is not None
            and self.upper_percentile < self.lower_percentile
        ):
            raise ValueError("upper percentile must not be below lower percentile")
        return self


class SourceDataset(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    source_dataset_id: str = Field(min_length=1, max_length=160)
    publisher: str = Field(min_length=1, max_length=200)
    product_name: str = Field(min_length=1, max_length=240)
    source_url: str = Field(min_length=1, max_length=2000)
    methodology_url: str | None = None
    terms_url: str | None = None
    license_status: LicenseStatus = LicenseStatus.UNKNOWN
    license_notes: str = Field(min_length=1, max_length=2000)
    update_frequency: str | None = None
    methodology: str = Field(min_length=1, max_length=2000)
    source_version_description: str = Field(min_length=1, max_length=1000)
    geographic_coverage: str = Field(min_length=1, max_length=500)
    known_limitations: tuple[str, ...] = ()


class HealthObservation(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    observation_id: str = Field(min_length=1, max_length=500)
    indicator_id: str = Field(min_length=1, max_length=200)
    condition_id: str = Field(min_length=1, max_length=160)
    geographic_unit: GeographicUnit
    period: ReportingPeriod
    strata: tuple[Stratum, ...] = ()
    value: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    unit: str = Field(min_length=1, max_length=160)
    numerator_semantics: str = Field(min_length=1, max_length=1000)
    denominator_semantics: str = Field(min_length=1, max_length=1000)
    statistic_classification: StatisticClassification
    source_dataset_id: str = Field(min_length=1, max_length=160)
    source_record_id: str | None = None
    source_vintage: str | None = None
    source_record_updated_at: datetime | None = None
    source_published_at: datetime | None = None
    extracted_at: datetime
    original_value: str | None = None
    source_table_reference: str | None = None
    denominator_reference: str | None = None
    sample_size: int | None = Field(default=None, ge=1)
    confidence_level: float | None = Field(default=None, gt=0, le=100)
    uncertainty: UncertaintyInterval | None = None
    status: ObservationStatus
    validation_status: ValidationStatus = ValidationStatus.NOT_ASSESSED
    limitations: tuple[str, ...] = ()

    @model_validator(mode="after")
    def validate_value_status(self) -> Self:
        if self.status == ObservationStatus.AVAILABLE and self.value is None:
            raise ValueError("available observations require a numeric value")
        if self.status != ObservationStatus.AVAILABLE and self.value is not None:
            raise ValueError("non-available observations must not contain a numeric value")
        if (
            self.uncertainty is not None
            and self.value is not None
            and not self.uncertainty.lower <= self.value <= self.uncertainty.upper
        ):
            raise ValueError("observation value must fall within its uncertainty bounds")
        return self


class QualityAssessment(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    source_dataset_id: str = Field(min_length=1, max_length=160)
    assessment_status: ValidationStatus
    assessed_at: datetime
    record_count: int = Field(ge=0)
    available_record_count: int = Field(ge=0)
    missing_record_count: int = Field(ge=0)
    suppressed_record_count: int = Field(ge=0)
    unavailable_record_count: int = Field(ge=0)
    checks: dict[str, bool] = Field(default_factory=dict)
    limitations: tuple[str, ...] = ()

    @model_validator(mode="after")
    def validate_counts(self) -> Self:
        classified = (
            self.available_record_count
            + self.missing_record_count
            + self.suppressed_record_count
            + self.unavailable_record_count
        )
        if classified != self.record_count:
            raise ValueError("quality counts must classify every record")
        return self


class HealthBurdenCatalog(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    conditions: tuple[Condition, ...]
    indicators: tuple[IndicatorDefinition, ...]
    sources: tuple[SourceDataset, ...]

    @model_validator(mode="after")
    def validate_references_and_unique_ids(self) -> Self:
        condition_ids = [item.condition_id for item in self.conditions]
        indicator_ids = [item.indicator_id for item in self.indicators]
        source_ids = [item.source_dataset_id for item in self.sources]
        if len(set(condition_ids)) != len(condition_ids):
            raise ValueError("condition identifiers must be unique")
        if len(set(indicator_ids)) != len(indicator_ids):
            raise ValueError("indicator identifiers must be unique")
        if len(set(source_ids)) != len(source_ids):
            raise ValueError("source dataset identifiers must be unique")
        if set(item.condition_id for item in self.indicators).difference(condition_ids):
            raise ValueError("indicator references an unknown condition")
        if set(item.source_dataset_id for item in self.indicators).difference(source_ids):
            raise ValueError("indicator references an unknown source dataset")
        return self


class HealthObservationSnapshot(BaseModel):
    """Immutable provider snapshot; context is storage scope, not observation geography."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    context_study_area_id: str = Field(min_length=1, max_length=120)
    source_dataset_id: str = Field(min_length=1, max_length=160)
    extracted_at: datetime
    observations: tuple[HealthObservation, ...]
    quality_assessment: QualityAssessment


class ServiceAvailability(StrEnum):
    AVAILABLE = "available"
    UNAVAILABLE = "unavailable"
    INSUFFICIENT_DATA = "insufficient_data"


class IndicatorAvailability(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    indicator: IndicatorDefinition
    status: AvailabilityStatus
    observation_count: int = Field(ge=0)
    reason: str | None = None


class IndicatorListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: ServiceAvailability
    indicators: tuple[IndicatorAvailability, ...]
    source_provenance: tuple[SourceDataset, ...]


class ObservationQueryResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: ServiceAvailability
    observations: tuple[HealthObservation, ...]
    total_count: int = Field(ge=0)
    offset: int = Field(ge=0)
    limit: int = Field(ge=1, le=1000)
    source_provenance: tuple[SourceDataset, ...]
    reason: str | None = None


class ObservationSummaryResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: ServiceAvailability
    observation: HealthObservation | None = None
    source_provenance: tuple[SourceDataset, ...]
    reason: str | None = None

    @model_validator(mode="after")
    def validate_result(self) -> Self:
        if (self.status == ServiceAvailability.AVAILABLE) != (self.observation is not None):
            raise ValueError("available summaries require exactly one observation")
        return self


class HealthBurdenStatusResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: ServiceAvailability
    study_area_id: str | None = None
    country_iso2: str | None = None
    indicator_id: str
    observation_count: int = Field(ge=0)
    source_status: AvailabilityStatus
    source_provenance: tuple[SourceDataset, ...]
    reason: str | None = None


class DataGap(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    period_label: str
    status: ObservationStatus
    reason: str


class HealthDataGapReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: ServiceAvailability
    indicator_id: str
    geographic_unit: GeographicUnit | None = None
    expected_periods: tuple[str, ...] = ()
    available_periods: tuple[str, ...] = ()
    gaps: tuple[DataGap, ...] = ()
    source_provenance: tuple[SourceDataset, ...]
    reason: str | None = None


class ComparabilityResult(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    comparable: bool
    reason: str
    source_provenance: tuple[SourceDataset, ...]


class GeographicContextLevel(StrEnum):
    STUDY_AREA = "study_area"
    PARENT_REGION = "parent_region"
    COUNTRY = "country"


class HealthBurdenContextResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: ServiceAvailability
    study_area_id: str
    study_area_region: str | None = None
    parent_region_name: str | None = None
    country_iso2: str
    study_area_observations: tuple[HealthObservation, ...] = ()
    parent_region_observations: tuple[HealthObservation, ...] = ()
    country_observations: tuple[HealthObservation, ...] = ()
    source_provenance: tuple[SourceDataset, ...] = ()
    limitations: tuple[str, ...] = ()
    reason: str | None = None


class TrendPoint(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    period_label: str
    start_date: date
    end_date: date
    value: float = Field(ge=0, allow_inf_nan=False)
    uncertainty: UncertaintyInterval | None = None
    source_vintage: str | None = None


class TemporalTrendResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: ServiceAvailability
    indicator_id: str
    indicator_name: str
    unit: str
    statistic_classification: StatisticClassification
    geographic_unit: GeographicUnit | None = None
    points: tuple[TrendPoint, ...] = ()
    start_period: str | None = None
    end_period: str | None = None
    absolute_change: float | None = None
    percent_change: float | None = None
    source_provenance: tuple[SourceDataset, ...] = ()
    limitations: tuple[str, ...] = ()
    reason: str | None = None
