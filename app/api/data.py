"""Read-only study-area and data-engineering API."""

import json
from pathlib import Path

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from app.data_engineering.catalog import list_catalog, list_study_areas
from app.data_engineering.schemas import DatasetCatalogRecord
from app.data_engineering.storage import study_area_directory
from app.geospatial.service import run_accessibility

router = APIRouter(prefix="/api", tags=["data"])


class DataStatus(BaseModel):
    """Study-area-scoped data status summary."""

    study_area_id: str | None = None
    study_area_count: int
    dataset_count: int
    validated_dataset_count: int


class AccessibilityStatus(BaseModel):
    study_area_id: str
    available: bool
    reason: str


@router.get("/study-areas")
def get_study_areas() -> list[dict[str, object]]:
    """List persisted study-area configuration metadata."""

    return [
        study_area.model_dump(mode="json")
        for study_area in list_study_areas()
    ]


@router.get("/data/catalog", response_model=list[DatasetCatalogRecord])
def get_data_catalog(
    study_area_id: str | None = Query(default=None, max_length=120),
) -> list[DatasetCatalogRecord]:
    """List catalog records, optionally for one study area."""

    return list_catalog(study_area_id)


@router.get("/data/status", response_model=DataStatus)
def get_data_status(
    study_area_id: str | None = Query(default=None, max_length=120),
) -> DataStatus:
    """Return counts only; no record means operational readiness is zero."""

    study_areas = list_study_areas()
    catalog = list_catalog(study_area_id)
    return DataStatus(
        study_area_id=study_area_id,
        study_area_count=len(study_areas),
        dataset_count=len(catalog),
        validated_dataset_count=sum(
            record.validation_status == "validated"
            for record in catalog
        ),
    )


@router.get("/data/quality")
def get_data_quality(
    study_area_id: str = Query(..., min_length=1, max_length=120),
) -> dict[str, object]:
    """Load structured quality reports for one study area."""

    if "/" in study_area_id or "\\" in study_area_id or ".." in study_area_id:
        raise HTTPException(status_code=422, detail="invalid study_area_id")
    quality_path: Path = study_area_directory(study_area_id) / "quality.json"
    if not quality_path.exists():
        raise HTTPException(status_code=404, detail="quality report not found")
    payload = json.loads(quality_path.read_text(encoding="utf-8"))
    return dict(payload)


@router.get("/accessibility/status")
def get_accessibility_status(
    study_area_id: str = Query(..., min_length=1, max_length=120),
) -> AccessibilityStatus:
    if "/" in study_area_id or "\\" in study_area_id or ".." in study_area_id:
        raise HTTPException(status_code=422, detail="invalid study_area_id")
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
) -> dict[str, object]:
    if "/" in study_area_id or "\\" in study_area_id or ".." in study_area_id:
        raise HTTPException(status_code=422, detail="invalid study_area_id")
    directory = study_area_directory(study_area_id)
    try:
        return run_accessibility(
            study_area_id,
            str(directory),
        )
    except (FileNotFoundError, ValueError, RuntimeError) as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@router.get("/accessibility/results")
def get_accessibility_results(
    study_area_id: str = Query(..., min_length=1, max_length=120),
) -> dict[str, object]:
    return get_accessibility_summary(study_area_id)


@router.get("/accessibility/coverage")
def get_accessibility_coverage(
    study_area_id: str = Query(..., min_length=1, max_length=120),
) -> dict[str, object]:
    summary = get_accessibility_summary(study_area_id)
    return {
        "study_area_id": study_area_id,
        "coverage": summary["coverage"],
    }
