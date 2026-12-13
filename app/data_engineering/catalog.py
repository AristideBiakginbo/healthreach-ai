"""Persistent JSON catalog and lightweight study-area registry."""

import json
from collections.abc import Iterable
from pathlib import Path

from pydantic import TypeAdapter

from app.data_engineering.schemas import DatasetCatalogRecord
from app.data_engineering.storage import metadata_directory
from app.domain.study_area import StudyArea

STUDY_AREA_ADAPTER = TypeAdapter(list[StudyArea])
CATALOG_ADAPTER = TypeAdapter(list[DatasetCatalogRecord])


def study_area_registry_path() -> Path:
    return metadata_directory() / "study_areas.json"


def catalog_path() -> Path:
    return metadata_directory() / "catalog.json"


def list_study_areas() -> list[StudyArea]:
    """Load persisted study areas without mixing them."""

    path = study_area_registry_path()
    if not path.exists():
        return []
    return STUDY_AREA_ADAPTER.validate_python(json.loads(path.read_text(encoding="utf-8")))


def save_study_area(study_area: StudyArea) -> StudyArea:
    """Register or replace one study area by its stable ID."""

    existing = {item.study_area_id: item for item in list_study_areas()}
    existing[study_area.study_area_id] = study_area
    study_area_registry_path().write_text(
        json.dumps(
            [item.model_dump(mode="json") for item in existing.values()],
            indent=2,
            sort_keys=True,
        ),
        encoding="utf-8",
    )
    return study_area


def get_study_area(study_area_id: str) -> StudyArea | None:
    return next(
        (item for item in list_study_areas() if item.study_area_id == study_area_id),
        None,
    )


def list_catalog(study_area_id: str | None = None) -> list[DatasetCatalogRecord]:
    """Load catalog records, optionally scoped to one study area."""

    path = catalog_path()
    if not path.exists():
        return []
    records = CATALOG_ADAPTER.validate_python(json.loads(path.read_text(encoding="utf-8")))
    if study_area_id is not None:
        return [item for item in records if item.study_area_id == study_area_id]
    return records


def save_catalog_records(records: Iterable[DatasetCatalogRecord]) -> list[DatasetCatalogRecord]:
    """Upsert catalog records by study area and dataset ID."""

    existing = {
        (item.study_area_id, item.dataset_id): item
        for item in list_catalog()
    }
    for record in records:
        existing[(record.study_area_id, record.dataset_id)] = record
    merged = list(existing.values())
    catalog_path().write_text(
        json.dumps(
            [item.model_dump(mode="json") for item in sorted(
                merged,
                key=lambda item: (item.study_area_id, item.dataset_id),
            )],
            indent=2,
        ),
        encoding="utf-8",
    )
    return merged
