"""Typed schemas for data catalog, datasets, and quality reports."""

from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class DatasetStatus(StrEnum):
    """Lifecycle state of a dataset."""

    CONFIGURED = "configured"
    DOWNLOADED = "downloaded"
    VALIDATED = "validated"
    FAILED = "failed"
    UNAVAILABLE = "unavailable"


class ValidationStatus(StrEnum):
    """Internal validity versus real-world coverage readiness."""

    NOT_ASSESSED = "not_assessed"
    VALID = "valid"
    INVALID = "invalid"
    VALIDATED = "validated"


class DataClassification(StrEnum):
    """Origin classification for a dataset."""

    REAL = "real"
    SYNTHETIC = "synthetic"


class DatasetCatalogRecord(BaseModel):
    """Machine-readable metadata and provenance for one dataset."""

    model_config = ConfigDict(extra="forbid")

    dataset_id: str = Field(min_length=1, max_length=160)
    study_area_id: str = Field(min_length=1, max_length=120)
    dataset_name: str = Field(min_length=1, max_length=160)
    source_organization: str = Field(min_length=1, max_length=160)
    source_url: str | None = None
    license_status: str = "Unknown"
    reference_year: int | None = None
    geographic_coverage: str = "Unknown"
    download_timestamp: str | None = None
    file_checksum: str | None = None
    data_format: str = "Unknown"
    crs: str | None = None
    record_count: int | None = Field(default=None, ge=0)
    classification: DataClassification
    availability_status: DatasetStatus
    validation_status: ValidationStatus = ValidationStatus.NOT_ASSESSED
    known_limitations: tuple[str, ...] = ()


class QualityReport(BaseModel):
    """Structured validity report for a processed dataset."""

    model_config = ConfigDict(extra="forbid")

    dataset_id: str
    study_area_id: str
    record_count: int = Field(ge=0)
    missing_value_counts: dict[str, int] = Field(default_factory=dict)
    duplicate_count: int = Field(ge=0)
    invalid_geometry_count: int = Field(ge=0)
    geographic_bounds: tuple[float, float, float, float] | None = None
    crs: str | None = None
    population_total: float | None = None
    road_connectivity: dict[str, int | bool] = Field(default_factory=dict)
    source_freshness: str | None = None
    known_limitations: tuple[str, ...] = ()
    readiness_status: Literal["not_ready", "ready"] = "not_ready"


class HealthcareFacility(BaseModel):
    """Standardized healthcare facility record."""

    facility_id: str
    study_area_id: str
    name: str
    facility_type: str
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    source: str
    source_id: str | None = None
    capacity: int | None = Field(default=None, ge=0)


class PopulationCell(BaseModel):
    """Standardized population estimate or synthetic population cell."""

    cell_id: str
    study_area_id: str
    population: float = Field(ge=0)
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    reference_year: int | None = Field(default=None, gt=0)


class RoadEdge(BaseModel):
    """Standardized directed road edge."""

    edge_id: str
    source_node: str
    target_node: str
    edge_key: int = 0
    length_m: float = Field(ge=0)
    road_type: str
    speed_kmh: float | None = Field(default=None, ge=0)
    speed_source: Literal["recorded", "estimated", "unknown"]
    travel_time_s: float | None = Field(default=None, ge=0)
