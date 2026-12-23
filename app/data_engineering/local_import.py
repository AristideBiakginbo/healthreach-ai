"""Study-area-scoped local dataset imports."""

import hashlib
import json
import logging
import os
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from pydantic import ValidationError

from app.data_engineering import storage
from app.data_engineering.catalog import list_catalog, list_study_areas, save_catalog_records
from app.data_engineering.classification import unambiguous_study_area_classification
from app.data_engineering.ingestion import import_local_geodata
from app.data_engineering.schemas import (
    DataClassification,
    DatasetCatalogRecord,
    DatasetStatus,
    ValidationStatus,
)
from app.data_engineering.storage import study_area_directory, validate_study_area_namespace

logger = logging.getLogger(__name__)
SUPPORTED_SUFFIXES = {".csv", ".geojson", ".json"}


class LocalImportError(ValueError):
    """An import rejection with a safe message suitable for the UI."""

    def __init__(self, user_message: str) -> None:
        super().__init__(user_message)
        self.user_message = user_message


def import_uploaded_dataset(
    file_name: str,
    content: bytes,
    study_area_id: str | None,
    classification: DataClassification | None,
) -> DatasetCatalogRecord:
    """Import one local file without overwriting existing files or catalog records."""

    display_name = Path(file_name).name
    suffix = Path(display_name).suffix.lower()
    if suffix not in SUPPORTED_SUFFIXES:
        raise LocalImportError(
            "Unsupported file type. Choose CSV or GeoJSON (.csv, .geojson, .json)."
        )
    if study_area_id is None:
        raise LocalImportError("Select a configured study area before importing.")
    try:
        safe_study_area_id = validate_study_area_namespace(study_area_id)
        configured = any(
            area.study_area_id == safe_study_area_id
            for area in list_study_areas()
        )
        records = tuple(list_catalog(safe_study_area_id))
    except (OSError, json.JSONDecodeError, ValidationError, ValueError) as error:
        raise LocalImportError(
            "Study-area or catalog metadata is unavailable. Select a configured area "
            "and try again."
        ) from error
    if not configured:
        raise LocalImportError(
            "The selected study area is not configured. Choose a configured area before importing."
        )

    inferred_classification = unambiguous_study_area_classification(
        safe_study_area_id,
        records,
    )
    if inferred_classification is not None and classification != inferred_classification:
        raise LocalImportError(
            "The import classification must match the study area's existing catalog classification."
        )
    if classification is None:
        raise LocalImportError("Choose whether this import is real or synthetic.")

    input_checksum = hashlib.sha256(content).hexdigest()
    dataset_id = f"{safe_study_area_id}-local-import-{input_checksum[:24]}"
    if any(record.dataset_id == dataset_id for record in records):
        raise LocalImportError(
            "This file content is already recorded for the selected study area."
        )

    raw_directory = storage.DATA_ROOT / "raw" / safe_study_area_id
    destination_directory = study_area_directory(safe_study_area_id)
    source_path = raw_directory / f"{input_checksum}{suffix}"
    destination_suffix = ".gpkg" if suffix == ".csv" else ".geojson"
    destination_path = destination_directory / (
        f"import-{input_checksum[:24]}{destination_suffix}"
    )
    if source_path.exists() or destination_path.exists():
        raise LocalImportError(
            "This file content already exists in the selected study area and was not overwritten."
        )
    raw_directory.mkdir(parents=True, exist_ok=True)
    staging_path = destination_directory / (
        f"import-staging-{uuid4().hex}{destination_suffix}"
    )

    try:
        with source_path.open("xb") as source_file:
            source_file.write(content)
    except FileExistsError as error:
        raise LocalImportError(
            "This file content is already being imported or recorded for the selected study area."
        ) from error
    except OSError as error:
        _remove_file(source_path)
        raise LocalImportError(
            "The uploaded file could not be saved. Check available storage and try again."
        ) from error

    try:
        frame = import_local_geodata(source_path, staging_path, "other")
    except (OSError, RuntimeError, TypeError, ValueError) as error:
        _remove_file(source_path)
        _remove_file(staging_path)
        if suffix == ".csv" and "CSV missing required columns" in str(error):
            message = "CSV imports require both latitude and longitude columns."
        elif suffix == ".csv":
            message = (
                "The CSV could not be read. Check its header, UTF-8 encoding, and "
                "numeric latitude and longitude values."
            )
        else:
            message = (
                "The GeoJSON could not be read. Check that it contains valid GeoJSON "
                "features and geometries."
            )
        raise LocalImportError(message) from error

    try:
        os.replace(staging_path, destination_path)
        output_checksum = hashlib.sha256(destination_path.read_bytes()).hexdigest()
        record = DatasetCatalogRecord(
            dataset_id=dataset_id,
            study_area_id=safe_study_area_id,
            dataset_name=display_name,
            source_organization="Local import",
            source_url=None,
            license_status="Unknown",
            download_timestamp=datetime.now(UTC).isoformat(),
            file_checksum=f"sha256:{output_checksum}",
            data_format=suffix.removeprefix(".").upper(),
            crs=str(frame.crs) if frame.crs else None,
            record_count=len(frame),
            classification=classification,
            availability_status=DatasetStatus.DOWNLOADED,
            validation_status=ValidationStatus.NOT_ASSESSED,
            known_limitations=(
                "Imported data has not been validated.",
            ),
        )
        save_catalog_records([record])
    except (OSError, RuntimeError, TypeError, ValueError) as error:
        _remove_file(source_path)
        _remove_file(destination_path)
        _remove_file(staging_path)
        raise LocalImportError(
            "The import could not be recorded. No dataset was added to the catalog."
        ) from error
    return record


def _remove_file(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError:
        logger.warning("Could not clean up an incomplete local import.", exc_info=True)
