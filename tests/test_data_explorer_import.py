"""Safe tests for study-area-scoped Data Explorer imports."""

import hashlib
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.data_engineering import catalog, local_import, storage
from app.data_engineering.schemas import (
    DataClassification,
    DatasetCatalogRecord,
    DatasetStatus,
    ValidationStatus,
)
from app.domain.study_area import DataAvailability, StudyArea
from app.main import app


def _area(study_area_id: str) -> StudyArea:
    return StudyArea(
        study_area_id=study_area_id,
        country_name="Test country",
        iso_country_code="GB",
        administrative_region=study_area_id,
        data_availability=DataAvailability.DATA_AVAILABLE,
    )


def _classification_record(
    study_area_id: str,
    classification: DataClassification,
) -> DatasetCatalogRecord:
    return DatasetCatalogRecord(
        dataset_id=f"{study_area_id}-{classification.value}-existing",
        study_area_id=study_area_id,
        dataset_name="Existing catalog entry",
        source_organization="Test source",
        classification=classification,
        availability_status=DatasetStatus.DOWNLOADED,
        validation_status=ValidationStatus.NOT_ASSESSED,
    )


def _install_metadata(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    areas: tuple[StudyArea, ...],
    classifications: dict[str, DataClassification],
) -> Path:
    data_root = tmp_path / "isolated-data"
    monkeypatch.setattr(storage, "DATA_ROOT", data_root)
    for area in areas:
        catalog.save_study_area(area)
    catalog.save_catalog_records(
        [
            _classification_record(study_area_id, classification)
            for study_area_id, classification in classifications.items()
        ]
    )
    return data_root


CSV_CONTENT = b"latitude,longitude,name\n32.0,-6.0,Clinic\n"


@pytest.mark.parametrize(
    "classification",
    [DataClassification.REAL, DataClassification.SYNTHETIC],
)
def test_upload_uses_selected_area_and_preserves_classification(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    classification: DataClassification,
) -> None:
    selected_id = "selected-area"
    other_id = "other-area"
    data_root = _install_metadata(
        tmp_path,
        monkeypatch,
        (_area(selected_id), _area(other_id)),
        {
            selected_id: classification,
            other_id: (
                DataClassification.SYNTHETIC
                if classification == DataClassification.REAL
                else DataClassification.REAL
            ),
        },
    )

    record = local_import.import_uploaded_dataset(
        "clinics.csv",
        CSV_CONTENT,
        selected_id,
        classification,
    )

    assert record.study_area_id == selected_id
    assert record.classification == classification
    assert record.availability_status == DatasetStatus.DOWNLOADED
    assert record.validation_status == ValidationStatus.NOT_ASSESSED
    source_path = (
        data_root
        / "raw"
        / selected_id
        / f"{hashlib.sha256(CSV_CONTENT).hexdigest()}.csv"
    )
    assert source_path.is_file()
    assert list((data_root / "processed" / selected_id).glob("import-*.gpkg"))
    assert not (data_root / "raw" / other_id).exists()
    assert not (data_root / "processed" / other_id).exists()

    with TestClient(app) as client:
        response = client.get("/data", params={"study_area_id": selected_id})

    assert response.status_code == 200
    expected_classification = (
        "Real data"
        if classification == DataClassification.REAL
        else "Synthetic demonstration"
    )
    assert f"Upload target · {selected_id} · {expected_classification}" in response.text
    assert "Dataset status" in response.text
    assert "Validation status" in response.text
    assert "downloaded" in response.text
    assert "not_assessed" in response.text


def test_import_rejects_missing_or_unconfigured_study_area(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _install_metadata(tmp_path, monkeypatch, (_area("configured"),), {})

    with pytest.raises(local_import.LocalImportError, match="Select a configured study area"):
        local_import.import_uploaded_dataset(
            "clinics.csv",
            CSV_CONTENT,
            None,
            DataClassification.REAL,
        )
    with pytest.raises(local_import.LocalImportError, match="not configured"):
        local_import.import_uploaded_dataset(
            "clinics.csv",
            CSV_CONTENT,
            "not-configured",
            DataClassification.REAL,
        )

    assert not (tmp_path / "isolated-data" / "raw").exists()


def test_import_requires_explicit_classification_when_catalog_is_ambiguous(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _install_metadata(
        tmp_path,
        monkeypatch,
        (_area("mixed-area"),),
        {"mixed-area": DataClassification.REAL},
    )
    catalog.save_catalog_records(
        [_classification_record("mixed-area", DataClassification.SYNTHETIC)]
    )

    with pytest.raises(local_import.LocalImportError, match="Choose whether"):
        local_import.import_uploaded_dataset(
            "clinics.csv",
            CSV_CONTENT,
            "mixed-area",
            None,
        )


def test_import_rejects_unsupported_extension_without_writing_files(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _install_metadata(tmp_path, monkeypatch, (_area("area"),), {})

    with pytest.raises(local_import.LocalImportError, match="Unsupported file type"):
        local_import.import_uploaded_dataset(
            "clinics.xlsx",
            b"not supported",
            "area",
            DataClassification.REAL,
        )

    assert not (tmp_path / "isolated-data" / "raw").exists()


def test_import_reports_missing_coordinate_fields(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _install_metadata(tmp_path, monkeypatch, (_area("area"),), {})

    with pytest.raises(
        local_import.LocalImportError,
        match="require both latitude and longitude",
    ):
        local_import.import_uploaded_dataset(
            "clinics.csv",
            b"name\nClinic\n",
            "area",
            DataClassification.REAL,
        )

    assert catalog.list_catalog("area") == []


@pytest.mark.parametrize(
    ("file_name", "content", "message"),
    [
        (
            "broken.csv",
            b'latitude,longitude\n"unterminated,2\n',
            "The CSV could not be read",
        ),
        (
            "broken.geojson",
            b'{"type":"FeatureCollection","features":[',
            "The GeoJSON could not be read",
        ),
    ],
)
def test_import_reports_invalid_csv_and_geojson(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    file_name: str,
    content: bytes,
    message: str,
) -> None:
    _install_metadata(tmp_path, monkeypatch, (_area("area"),), {})

    with pytest.raises(local_import.LocalImportError, match=message):
        local_import.import_uploaded_dataset(
            file_name,
            content,
            "area",
            DataClassification.REAL,
        )

    assert catalog.list_catalog("area") == []


def test_ingestion_failure_has_safe_user_message_and_no_catalog_record(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _install_metadata(tmp_path, monkeypatch, (_area("area"),), {})

    def fail_ingestion(*args: object, **kwargs: object) -> None:
        raise RuntimeError("internal C:/private/path")

    monkeypatch.setattr(local_import, "import_local_geodata", fail_ingestion)

    with pytest.raises(local_import.LocalImportError) as error:
        local_import.import_uploaded_dataset(
            "clinics.geojson",
            b'{"type":"FeatureCollection","features":[]}',
            "area",
            DataClassification.REAL,
        )

    assert "internal" not in error.value.user_message
    assert "private" not in error.value.user_message
    assert catalog.list_catalog("area") == []
    assert not list((tmp_path / "isolated-data" / "processed" / "area").glob("import-*"))


def test_duplicate_upload_is_rejected_without_overwriting_existing_data(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _install_metadata(
        tmp_path,
        monkeypatch,
        (_area("area"),),
        {"area": DataClassification.REAL},
    )

    first = local_import.import_uploaded_dataset(
        "clinics.csv",
        CSV_CONTENT,
        "area",
        DataClassification.REAL,
    )
    output_path = next(
        (tmp_path / "isolated-data" / "processed" / "area").glob("import-*.gpkg")
    )
    original_checksum = hashlib.sha256(output_path.read_bytes()).hexdigest()

    with pytest.raises(local_import.LocalImportError, match="already recorded"):
        local_import.import_uploaded_dataset(
            "renamed-clinics.csv",
            CSV_CONTENT,
            "area",
            DataClassification.REAL,
        )

    records = catalog.list_catalog("area")
    assert any(record.dataset_id == first.dataset_id for record in records)
    assert hashlib.sha256(output_path.read_bytes()).hexdigest() == original_checksum
