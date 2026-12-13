"""Read-only study-area and data-engineering API."""

import json
from pathlib import Path

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from app.data_engineering.catalog import list_catalog, list_study_areas
from app.data_engineering.schemas import DatasetCatalogRecord
from app.data_engineering.storage import study_area_directory

router = APIRouter(prefix="/api", tags=["data"])


class DataStatus(BaseModel):
    """Study-area-scoped data status summary."""

    study_area_id: str | None = None
    study_area_count: int
    dataset_count: int
    validated_dataset_count: int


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
