"""Country-independent configuration for a geographic study area."""

from enum import StrEnum
from typing import Annotated, Self
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import pycountry
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

ISO3166Alpha2 = Annotated[
    str,
    StringConstraints(pattern=r"^[A-Z]{2}$", strip_whitespace=True, to_upper=True),
]
ISO4217CurrencyCode = Annotated[
    str,
    StringConstraints(pattern=r"^[A-Z]{3}$", strip_whitespace=True, to_upper=True),
]
PositiveMinutes = Annotated[int, Field(gt=0)]


class DataAvailability(StrEnum):
    """Data readiness labels; validated means checked for a specific study area."""

    NOT_ASSESSED = "not_assessed"
    SOURCES_IDENTIFIED = "sources_identified"
    DATA_AVAILABLE = "data_available"
    VALIDATED = "validated"
    UNAVAILABLE = "unavailable"


class GeographicBounds(BaseModel):
    """WGS84 longitude/latitude bounds; east may be west of west across the dateline."""

    model_config = ConfigDict(frozen=True)

    west: float = Field(ge=-180, le=180, allow_inf_nan=False)
    south: float = Field(ge=-90, le=90, allow_inf_nan=False)
    east: float = Field(ge=-180, le=180, allow_inf_nan=False)
    north: float = Field(ge=-90, le=90, allow_inf_nan=False)

    @model_validator(mode="after")
    def validate_latitude_order(self) -> Self:
        if self.north <= self.south:
            raise ValueError("north must be greater than south")
        return self


class StudyArea(BaseModel):
    """Portable study-area metadata, independent from any country-specific analysis."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    study_area_id: str = Field(min_length=1, max_length=120)
    country_name: str = Field(min_length=1, max_length=120)
    iso_country_code: ISO3166Alpha2
    administrative_region: str | None = None
    administrative_level: int | None = Field(default=None, ge=0)
    geographic_boundary_reference: str | None = None
    geographic_bounds: GeographicBounds | None = None
    projected_crs: str | None = None
    population_reference_year: int | None = Field(default=None, gt=0)
    dataset_references: tuple[str, ...] = ()
    travel_mode: str | None = None
    accessibility_thresholds_minutes: tuple[PositiveMinutes, ...] = ()
    timezone: str | None = None
    currency: ISO4217CurrencyCode | None = None
    data_availability: DataAvailability = DataAvailability.NOT_ASSESSED

    @field_validator("iso_country_code", "currency", mode="before")
    @classmethod
    def normalize_identifiers(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip().upper()
        return value

    @field_validator("timezone")
    @classmethod
    def timezone_must_be_iana(cls, value: str | None) -> str | None:
        if value is None:
            return None
        try:
            ZoneInfo(value)
        except ZoneInfoNotFoundError as error:
            raise ValueError("timezone must be a recognized IANA timezone") from error
        return value

    @field_validator("iso_country_code")
    @classmethod
    def iso_country_code_must_be_assigned(cls, value: str) -> str:
        if pycountry.countries.get(alpha_2=value) is None:
            raise ValueError("iso_country_code must be an assigned ISO 3166-1 alpha-2 code")
        return value
