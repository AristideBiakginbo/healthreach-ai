"""Read-only study-area and data-engineering API."""

import json
import re
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from app.auth.dependencies import require_principal, require_study_area
from app.auth.models import Principal
from app.auth.store import can_access_study_area
from app.data_engineering.catalog import list_catalog, list_study_areas
from app.data_engineering.schemas import DataClassification, DatasetCatalogRecord
from app.data_engineering.storage import study_area_directory
from app.geospatial.service import run_accessibility

REQUIRE_PRINCIPAL = Depends(require_principal)

router = APIRouter(prefix="/api", tags=["data"])

STUDY_AREA_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,119}$")


def validate_study_area_id(study_area_id: str) -> str:
    if not STUDY_AREA_PATTERN.fullmatch(study_area_id):
        raise HTTPException(status_code=422, detail="invalid study_area_id")
    return study_area_id


class DataStatus(BaseModel):
    """Study-area-scoped catalog counts, not operational readiness."""

    study_area_id: str | None = None
    study_area_count: int
    dataset_count: int
    validated_dataset_count: int
    real_dataset_count: int
    synthetic_dataset_count: int


class AccessibilityStatus(BaseModel):
    study_area_id: str
    available: bool
    reason: str


@router.get("/study-areas")
def get_study_areas(
    principal: Principal = REQUIRE_PRINCIPAL,
) -> list[dict[str, object]]:
    """List persisted study-area configuration metadata."""

    return [
        study_area.model_dump(mode="json")
        for study_area in list_study_areas()
        if can_access_study_area(principal, study_area.study_area_id)
    ]


@router.get("/data/catalog", response_model=list[DatasetCatalogRecord])
def get_data_catalog(
    study_area_id: str | None = Query(default=None, max_length=120),
    principal: Principal = REQUIRE_PRINCIPAL,
) -> list[DatasetCatalogRecord]:
    """List catalog records, optionally for one study area."""

    if study_area_id is not None:
        require_study_area(principal, study_area_id)
    return list_catalog(study_area_id)


@router.get("/data/status", response_model=DataStatus)
def get_data_status(
    study_area_id: str | None = Query(default=None, max_length=120),
    principal: Principal = REQUIRE_PRINCIPAL,
) -> DataStatus:
    """Return study-area and catalog counts without asserting service readiness."""

    if study_area_id is not None:
        require_study_area(principal, study_area_id)
    study_areas = [
        area for area in list_study_areas()
        if can_access_study_area(principal, area.study_area_id)
    ]
    catalog = list_catalog(study_area_id)
    return DataStatus(
        study_area_id=study_area_id,
        study_area_count=len(study_areas),
        dataset_count=len(catalog),
        validated_dataset_count=sum(
            record.validation_status == "validated" for record in catalog
        ),
        real_dataset_count=sum(
            record.classification == DataClassification.REAL
            for record in catalog
        ),
        synthetic_dataset_count=sum(
            record.classification == DataClassification.SYNTHETIC
            for record in catalog
        ),
    )


@router.get("/data/quality")
def get_data_quality(
    study_area_id: str = Query(..., min_length=1, max_length=120),
    principal: Principal = REQUIRE_PRINCIPAL,
) -> dict[str, object]:
    """Load structured quality reports for one study area."""

    if "/" in study_area_id or "\\" in study_area_id or ".." in study_area_id:
        raise HTTPException(status_code=422, detail="invalid study_area_id")
    require_study_area(principal, study_area_id)
    quality_path: Path = study_area_directory(study_area_id) / "quality.json"
    if not quality_path.exists():
        raise HTTPException(status_code=404, detail="quality report not found")
    payload = json.loads(quality_path.read_text(encoding="utf-8"))
    return dict(payload)


@router.get("/accessibility/status")
def get_accessibility_status(
    study_area_id: str = Query(..., min_length=1, max_length=120),
    principal: Principal = REQUIRE_PRINCIPAL,
) -> AccessibilityStatus:
    validate_study_area_id(study_area_id)
    require_study_area(principal, study_area_id)
    directory = study_area_directory(study_area_id)
    required = (
        "administrative.geojson",
        "population.tif",
        "facilities.geojson",
        "roads.graphml",
    )
    missing = [name for name in required if not (directory / name).exists()]
    if missing:
        return AccessibilityStatus(
            study_area_id=study_area_id,
            available=False,
            reason=f"Missing required datasets: {', '.join(missing)}",
        )
    return AccessibilityStatus(
        study_area_id=study_area_id,
        available=True,
        reason="Required datasets are present.",
    )


@router.get("/accessibility/summary")
def get_accessibility_summary(
    study_area_id: str = Query(..., min_length=1, max_length=120),
    thresholds: str | None = Query(default=None, max_length=120),
    facility_types: str | None = Query(default=None, max_length=300),
    maximum_population_snap_m: float = Query(default=5000, ge=0, le=100000),
    maximum_facility_snap_m: float = Query(default=5000, ge=0, le=100000),
    connector_speed_mps: float = Query(default=1.4, gt=0, le=100),
    principal: Principal = REQUIRE_PRINCIPAL,
) -> dict[str, object]:
    validate_study_area_id(study_area_id)
    require_study_area(principal, study_area_id)
    try:
        threshold_tuple = (
            None
            if thresholds is None
            else tuple(
                int(value.strip())
                for value in thresholds.split(",")
                if value.strip()
            )
        )
    except ValueError as error:
        raise HTTPException(status_code=422, detail="invalid thresholds") from error
    if threshold_tuple is not None:
        if not threshold_tuple or len(set(threshold_tuple)) != len(threshold_tuple):
            raise HTTPException(
                status_code=422,
                detail="thresholds must be unique positive values",
            )
        if any(threshold <= 0 or threshold > 1440 for threshold in threshold_tuple):
            raise HTTPException(status_code=422, detail="invalid threshold range")
    facility_tuple = tuple(
        value.strip()
        for value in (facility_types or "").split(",")
        if value.strip()
    )
    directory = study_area_directory(study_area_id)
    try:
        return run_accessibility(
            study_area_id,
            str(directory),
            threshold_tuple,
            facility_tuple,
            maximum_population_snap_m,
            maximum_facility_snap_m,
            connector_speed_mps,
        )
    except (FileNotFoundError, ValueError, RuntimeError) as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@router.get("/accessibility/results")
def get_accessibility_results(
    study_area_id: str = Query(..., min_length=1, max_length=120),
    thresholds: str | None = Query(default=None, max_length=120),
    facility_types: str | None = Query(default=None, max_length=300),
    principal: Principal = REQUIRE_PRINCIPAL,
) -> dict[str, object]:
    require_study_area(principal, study_area_id)
    return get_accessibility_summary(
        study_area_id,
        thresholds,
        facility_types,
        5000,
        5000,
        1.4,
        principal,
    )


@router.get("/accessibility/coverage")
def get_accessibility_coverage(
    study_area_id: str = Query(..., min_length=1, max_length=120),
    thresholds: str | None = Query(default=None, max_length=120),
    facility_types: str | None = Query(default=None, max_length=300),
    principal: Principal = REQUIRE_PRINCIPAL,
) -> dict[str, object]:
    require_study_area(principal, study_area_id)
    summary = get_accessibility_summary(
        study_area_id,
        thresholds,
        facility_types,
        5000,
        5000,
        1.4,
        principal,
    )
    return {
        "study_area_id": study_area_id,
        "coverage": summary["coverage"],
    }
