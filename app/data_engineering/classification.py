"""Classification helpers for study-area catalog records."""

from app.data_engineering.schemas import DataClassification, DatasetCatalogRecord


def study_area_classifications(
    study_area_id: str,
    catalog_records: tuple[DatasetCatalogRecord, ...],
) -> frozenset[DataClassification]:
    return frozenset(
        record.classification
        for record in catalog_records
        if record.study_area_id == study_area_id
    )


def unambiguous_study_area_classification(
    study_area_id: str,
    catalog_records: tuple[DatasetCatalogRecord, ...],
) -> DataClassification | None:
    classifications = study_area_classifications(study_area_id, catalog_records)
    if len(classifications) != 1:
        return None
    return next(iter(classifications))
