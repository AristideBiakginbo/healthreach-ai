"""Shared study-area classification and default-selection policy."""

from app.data_engineering.classification import study_area_classifications
from app.data_engineering.schemas import (
    DataClassification,
    DatasetCatalogRecord,
    DatasetStatus,
    ValidationStatus,
)
from app.domain.study_area import DataAvailability, StudyArea


def study_area_classification_label(
    study_area_id: str,
    catalog_records: tuple[DatasetCatalogRecord, ...],
) -> str:
    classifications = study_area_classifications(study_area_id, catalog_records)
    if classifications == {DataClassification.REAL}:
        return "Real data"
    if classifications == {DataClassification.SYNTHETIC}:
        return "Synthetic demonstration"
    if classifications == {DataClassification.REAL, DataClassification.SYNTHETIC}:
        return "Mixed real and synthetic data"
    return "Data classification unavailable"


def select_default_study_area(
    study_areas: tuple[StudyArea, ...],
    catalog_records: tuple[DatasetCatalogRecord, ...],
    preferred_real_pilot_study_area_id: str | None = None,
) -> StudyArea | None:
    """Choose a validated real pilot first, then a deterministic eligible area."""

    eligible_areas = [
        area
        for area in study_areas
        if area.data_availability != DataAvailability.UNAVAILABLE
        and _has_validated_catalog_record(area.study_area_id, catalog_records)
    ]
    if preferred_real_pilot_study_area_id:
        preferred = next(
            (
                area
                for area in eligible_areas
                if area.study_area_id == preferred_real_pilot_study_area_id
                and area.data_availability == DataAvailability.VALIDATED
                and study_area_classifications(area.study_area_id, catalog_records)
                == {DataClassification.REAL}
            ),
            None,
        )
        if preferred is not None:
            return preferred

    return min(
        eligible_areas,
        key=lambda area: (
            _classification_rank(area.study_area_id, catalog_records),
            area.study_area_id.casefold(),
            area.study_area_id,
        ),
        default=None,
    )


def _has_validated_catalog_record(
    study_area_id: str,
    catalog_records: tuple[DatasetCatalogRecord, ...],
) -> bool:
    return any(
        record.study_area_id == study_area_id
        and record.availability_status == DatasetStatus.VALIDATED
        and record.validation_status == ValidationStatus.VALIDATED
        for record in catalog_records
    )


def _classification_rank(
    study_area_id: str,
    catalog_records: tuple[DatasetCatalogRecord, ...],
) -> int:
    classifications = study_area_classifications(study_area_id, catalog_records)
    if classifications == {DataClassification.REAL}:
        return 0
    if classifications == {DataClassification.REAL, DataClassification.SYNTHETIC}:
        return 1
    if classifications == {DataClassification.SYNTHETIC}:
        return 2
    return 3
