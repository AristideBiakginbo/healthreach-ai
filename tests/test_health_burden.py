"""Offline tests for the health-burden foundation and WHO vertical slice."""

import json
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.data_engineering import storage
from app.health_burden import ingestion
from app.health_burden.aggregation import (
    IncompatibleAggregationError,
    aggregate_observations,
)
from app.health_burden.catalog import (
    WHO_TB_INCIDENCE_INDICATOR_CODE,
    WHO_TB_INCIDENCE_INDICATOR_ID,
    WHO_TB_SOURCE_DATASET_ID,
    get_indicator,
    load_health_burden_catalog,
)
from app.health_burden.providers import who_gho
from app.health_burden.providers.who_gho import (
    WHOProviderError,
    build_who_gho_url,
    fetch_who_gho_tb_incidence,
    parse_who_gho_records,
)
from app.health_burden.schemas import (
    GeographicUnit,
    GeographyType,
    HealthObservation,
    ObservationStatus,
    StatisticClassification,
    UncertaintyInterval,
    ValidationStatus,
)
from app.health_burden.service import (
    check_observations_comparable,
    get_health_burden_observations,
    get_health_burden_status,
    list_available_health_indicators,
    report_health_data_gaps,
    summarize_health_burden_observation,
)
from app.health_burden.validation import validate_observations
from app.main import app

EXTRACTED_AT = datetime(2026, 12, 1, tzinfo=UTC)
SOURCE_DATE = "2026-11-12T00:00:00+00:00"

# Synthetic fixture values exercise parsing only; they are not WHO estimates.


def _record(
    year: int = 2024,
    *,
    value: float | None = 12.5,
    low: float | None = 10.0,
    high: float | None = 15.0,
    country: str = "MAR",
    indicator_code: str | None = WHO_TB_INCIDENCE_INDICATOR_CODE,
) -> dict[str, object]:
    row: dict[str, object] = {
        "Id": f"fixture-{year}",
        "SpatialDimType": "COUNTRY",
        "SpatialDim": country,
        "TimeDimType": "YEAR",
        "TimeDim": year,
        "Value": str(value) if value is not None else None,
        "NumericValue": value,
        "Low": low,
        "High": high,
        "Date": SOURCE_DATE,
        "Dim1": None,
        "Dim2": None,
        "Dim3": None,
    }
    if indicator_code is not None:
        row["IndicatorCode"] = indicator_code
    return row


def _observation(
    year: int = 2024,
    *,
    value: float | None = 12.5,
    low: float | None = 10.0,
    high: float | None = 15.0,
    country: str = "MAR",
    source_date: str = SOURCE_DATE,
) -> HealthObservation:
    row = _record(year, value=value, low=low, high=high, country=country)
    row["Date"] = source_date
    return parse_who_gho_records([row], country, EXTRACTED_AT)[0]


@pytest.fixture
def isolated_data_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(storage, "DATA_ROOT", tmp_path)
    metadata_directory = tmp_path / "metadata"
    metadata_directory.mkdir()
    project_metadata = Path(__file__).parents[1] / "data" / "metadata"
    (metadata_directory / "study_areas.json").write_text(
        (project_metadata / "study_areas.json").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    return tmp_path


def _ingest_fixture_snapshot() -> object:
    return ingestion.ingest_who_tb_incidence(
        context_study_area_id="morocco-azilal",
        country_iso3="MAR",
        extracted_at=EXTRACTED_AT,
        fetcher=lambda _country, _timeout, extracted_at: parse_who_gho_records(
            [_record(2024), _record(2025, value=0.0, low=0.0, high=0.0)],
            "MAR",
            extracted_at,
        ),
    )


def test_catalog_is_typed_and_marks_who_reuse_for_review() -> None:
    catalog = load_health_burden_catalog()

    assert len(catalog.indicators) >= 1
    indicator = get_indicator(WHO_TB_INCIDENCE_INDICATOR_ID)
    assert indicator is not None
    source = next(
        s for s in catalog.sources if s.source_dataset_id == WHO_TB_SOURCE_DATASET_ID
    )
    assert indicator.source_indicator_code == "MDG_0000000020"
    assert indicator.measure_type.value == "incidence_rate"
    assert indicator.unit == "cases per 100 000 population per year"
    assert indicator.statistic_classification == StatisticClassification.MODELED
    assert source.license_status.value == "review_required"


def test_who_adapter_preserves_country_rate_uncertainty_and_vintage() -> None:
    observation = _observation()

    assert observation.geographic_unit.country_iso3 == "MAR"
    assert observation.geographic_unit.geography_type == GeographyType.COUNTRY
    assert observation.geographic_unit.source_geography_code == "MAR"
    assert observation.period.label == "2024"
    assert observation.unit == "cases per 100 000 population per year"
    assert observation.statistic_classification == StatisticClassification.MODELED
    assert observation.source_dataset_id == WHO_TB_SOURCE_DATASET_ID
    assert observation.source_vintage == SOURCE_DATE
    assert observation.source_record_updated_at == datetime.fromisoformat(SOURCE_DATE)
    assert observation.uncertainty is not None
    assert (observation.uncertainty.lower, observation.uncertainty.upper) == (10.0, 15.0)
    assert observation.uncertainty.lower_percentile == 5
    assert observation.uncertainty.upper_percentile == 95
    assert observation.validation_status == ValidationStatus.VALID


def test_missing_indicator_code_and_mismatched_geography_are_rejected() -> None:
    with pytest.raises(WHOProviderError, match="indicator code"):
        parse_who_gho_records(
            [_record(indicator_code=None)],
            "MAR",
            EXTRACTED_AT,
        )
    with pytest.raises(WHOProviderError, match="outside the requested country"):
        parse_who_gho_records([_record(country="USA")], "MAR", EXTRACTED_AT)


def test_invalid_uncertainty_and_duplicate_periods_are_rejected() -> None:
    with pytest.raises(ValidationError, match="upper bound"):
        UncertaintyInterval(lower=20, upper=10, meaning="fixture")
    with pytest.raises(WHOProviderError, match="duplicate country-year"):
        parse_who_gho_records(
            [_record(2024), _record(2024, value=13.0)],
            "MAR",
            EXTRACTED_AT,
        )
    with pytest.raises(WHOProviderError, match="uncertainty bounds"):
        parse_who_gho_records(
            [_record(2024, low=20, high=10)],
            "MAR",
            EXTRACTED_AT,
        )


def test_missing_zero_and_empty_periods_are_distinct() -> None:
    zero = _observation(2024, value=0.0, low=0.0, high=0.0)
    missing = _observation(2025, value=None, low=None, high=None)

    assert zero.status == ObservationStatus.AVAILABLE
    assert zero.value == 0
    assert missing.status == ObservationStatus.MISSING
    assert missing.value is None
    assert parse_who_gho_records([], "MAR", EXTRACTED_AT) == ()


def test_adapter_url_is_country_filtered_and_invalid_country_fails() -> None:
    url = build_who_gho_url("mar")
    query = parse_qs(urlsplit(url).query)

    assert url.startswith("https://ghoapi.azureedge.net/api/")
    assert query["$filter"] == ["SpatialDim eq 'MAR'"]
    with pytest.raises(ValueError, match="ISO 3166"):
        build_who_gho_url("ZZZ")


def test_explicit_provider_fetch_handles_empty_and_malformed_responses(monkeypatch) -> None:
    class FakeResponse:
        status = 200
        headers = {"Content-Type": "application/json"}

        def __init__(self, payload: bytes) -> None:
            self.payload = payload

        def __enter__(self) -> "FakeResponse":
            return self

        def __exit__(self, *_args: object) -> None:
            return None

        def read(self, _size: int) -> bytes:
            return self.payload

    monkeypatch.setattr(
        who_gho,
        "urlopen",
        lambda *_args, **_kwargs: FakeResponse(b'{"value": []}'),
    )
    assert fetch_who_gho_tb_incidence("MAR", extracted_at=EXTRACTED_AT) == ()

    monkeypatch.setattr(who_gho, "urlopen", lambda *_args, **_kwargs: FakeResponse(b"{invalid"))
    with pytest.raises(WHOProviderError, match="malformed JSON"):
        fetch_who_gho_tb_incidence("MAR", extracted_at=EXTRACTED_AT)

    def timeout(*_args: object, **_kwargs: object) -> None:
        raise TimeoutError("fixture timeout")

    monkeypatch.setattr(who_gho, "urlopen", timeout)
    with pytest.raises(WHOProviderError, match="timed out"):
        fetch_who_gho_tb_incidence("MAR", extracted_at=EXTRACTED_AT)


def test_provider_rejects_malformed_rows_and_unsafe_next_links(monkeypatch) -> None:
    class FakeResponse:
        status = 200
        headers = {"Content-Type": "application/json"}

        def __enter__(self) -> "FakeResponse":
            return self

        def __exit__(self, *_args: object) -> None:
            return None

        def read(self, _size: int) -> bytes:
            return json.dumps(
                {"value": [], "@odata.nextLink": "https://example.com/api/next"}
            ).encode()

    monkeypatch.setattr(who_gho, "urlopen", lambda *_args, **_kwargs: FakeResponse())
    with pytest.raises(WHOProviderError, match="unexpected pagination URL"):
        fetch_who_gho_tb_incidence("MAR", extracted_at=EXTRACTED_AT)

    with pytest.raises(WHOProviderError, match="annual periods"):
        parse_who_gho_records(
            [{**_record(), "TimeDimType": "MONTH"}],
            "MAR",
            EXTRACTED_AT,
        )


def test_catalog_validation_rejects_changed_indicator_semantics() -> None:
    observation = _observation()
    invalid = observation.model_copy(update={"unit": "cases"})

    with pytest.raises(ValueError, match="unit"):
        validate_observations([invalid], load_health_burden_catalog())


def test_exact_geography_only_aggregation_rejects_country_to_province() -> None:
    observation = _observation()
    azilal = GeographicUnit(
        geographic_unit_id="azilal",
        name="Azilal",
        geography_type=GeographyType.ADMINISTRATIVE,
        country_iso2="MA",
        country_iso3="MAR",
        source_geography_code="MAR-ADM2-96644757",
        source_geography_code_system="geoBoundaries",
        source_geography_level="ADM2",
        boundary_reference="MAR-ADM2-96644757",
    )

    with pytest.raises(IncompatibleAggregationError, match="cannot be downscaled"):
        aggregate_observations([observation], azilal)
    assert aggregate_observations([observation], observation.geographic_unit) == observation


def test_provider_rejects_non_country_geography() -> None:
    with pytest.raises(WHOProviderError, match="country-level"):
        parse_who_gho_records(
            [{**_record(), "SpatialDimType": "ADM2"}],
            "MAR",
            EXTRACTED_AT,
        )


def test_ingestion_keeps_country_geography_separate_from_storage_context(
    isolated_data_root: Path,
) -> None:
    snapshot = _ingest_fixture_snapshot()

    assert snapshot.context_study_area_id == "morocco-azilal"
    assert snapshot.observations[0].geographic_unit.geography_type == GeographyType.COUNTRY
    assert snapshot.observations[0].geographic_unit.source_geography_code == "MAR"
    assert snapshot.quality_assessment.record_count == 2
    assert len(list((isolated_data_root / "processed").rglob("*.json"))) == 1


def test_ingestion_rejects_provider_results_for_another_country(
    isolated_data_root: Path,
) -> None:
    with pytest.raises(ValueError, match="outside the requested country"):
        ingestion.ingest_who_tb_incidence(
            context_study_area_id="morocco-azilal",
            country_iso3="MAR",
            extracted_at=EXTRACTED_AT,
            fetcher=lambda _country, _timeout, extracted_at: parse_who_gho_records(
                [_record(country="USA")],
                "USA",
                extracted_at,
            ),
        )
    assert not list((isolated_data_root / "processed").rglob("*.json"))


def test_services_return_country_data_and_azilal_unavailable(
    isolated_data_root: Path,
) -> None:
    _ingest_fixture_snapshot()

    country = get_health_burden_observations(
        country_iso2="ma",
        indicator_id=WHO_TB_INCIDENCE_INDICATOR_ID,
    )
    local = get_health_burden_observations(
        study_area_id="morocco-azilal",
        indicator_id=WHO_TB_INCIDENCE_INDICATOR_ID,
    )
    summary = summarize_health_burden_observation(
        country_iso2="MA",
        indicator_id=WHO_TB_INCIDENCE_INDICATOR_ID,
        year=2024,
    )
    gaps = report_health_data_gaps(
        country_iso2="MA",
        start_year=2023,
        end_year=2025,
    )
    status = get_health_burden_status(study_area_id="morocco-azilal")

    assert country.status.value == "available"
    assert [item.period.label for item in country.observations] == ["2024", "2025"]
    assert country.observations[1].value == 0
    assert len(country.source_provenance) == 1
    assert local.status.value == "unavailable"
    assert "not downscaled" in local.reason
    assert summary.observation is not None and summary.observation.period.label == "2024"
    assert gaps.available_periods == ("2024", "2025")
    assert gaps.gaps[0].period_label == "2023"
    assert status.status.value == "unavailable"
    assert status.source_provenance[0].source_dataset_id == WHO_TB_SOURCE_DATASET_ID


def test_indicator_listing_and_no_snapshot_gap_are_explicit(
    isolated_data_root: Path,
) -> None:
    listing = list_available_health_indicators(study_area_id="morocco-azilal")
    country_listing = list_available_health_indicators(country_iso2="MA")
    gaps = report_health_data_gaps(
        country_iso2="MA",
        start_year=2024,
        end_year=2024,
    )

    assert listing.indicators[0].status.value == "unavailable"
    assert country_listing.indicators[0].status.value == "source_identified"
    assert listing.source_provenance[0].source_dataset_id == WHO_TB_SOURCE_DATASET_ID
    assert gaps.status.value == "unavailable"
    assert gaps.expected_periods == ("2024",)
    assert "not zero" in gaps.reason


def test_comparability_requires_matching_source_vintage_and_validation() -> None:
    left = _observation(2023)
    right = _observation(2024)
    compatible = check_observations_comparable(left, right)
    different_vintage = check_observations_comparable(
        left,
        _observation(2024, source_date="2026-11-13T00:00:00+00:00"),
    )

    assert compatible.comparable
    assert compatible.source_provenance[0].source_dataset_id == WHO_TB_SOURCE_DATASET_ID
    assert not different_vintage.comparable
    assert "vintages" in different_vintage.reason


def test_read_only_api_contracts_never_call_the_provider(
    isolated_data_root: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _ingest_fixture_snapshot()

    def fail_if_called(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("a read-only endpoint tried to fetch WHO data")

    monkeypatch.setattr(ingestion, "fetch_who_gho_tb_incidence", fail_if_called)
    with TestClient(app) as client:
        indicators = client.get(
            "/api/health-burden/indicators",
            params={"country_iso2": "MA"},
        )
        observations = client.get(
            "/api/health-burden/observations",
            params={"country_iso2": "MA"},
        )
        summary = client.get(
            "/api/health-burden/summary",
            params={"country_iso2": "MA", "year": 2024},
        )
        status = client.get(
            "/api/health-burden/status",
            params={"study_area_id": "morocco-azilal"},
        )
        gaps = client.get(
            "/api/health-burden/gaps",
            params={"country_iso2": "MA", "start_year": 2023, "end_year": 2025},
        )

    assert indicators.status_code == 200
    assert indicators.json()["source_provenance"][0]["source_dataset_id"] == (
        WHO_TB_SOURCE_DATASET_ID
    )
    assert observations.status_code == 200
    assert observations.json()["observations"][0]["geographic_unit"]["source_geography_code"] == (
        "MAR"
    )
    assert summary.status_code == 200
    assert summary.json()["observation"]["statistic_classification"] == "modeled"
    assert status.status_code == 200
    assert status.json()["status"] == "unavailable"
    assert gaps.status_code == 200
    assert gaps.json()["gaps"][0]["period_label"] == "2023"


def test_api_requires_exactly_one_geographic_scope() -> None:
    with TestClient(app) as client:
        response = client.get("/api/health-burden/observations")

    assert response.status_code == 422


def _write_curated_csv(path: Path, rows: list[dict[str, object]]) -> Path:
    import csv

    fieldnames = [
        "indicator_id",
        "geographic_unit_id",
        "geographic_name",
        "geography_type",
        "country_iso2",
        "country_iso3",
        "source_geography_code",
        "source_geography_code_system",
        "source_geography_level",
        "parent_geographic_unit_id",
        "boundary_reference",
        "period_start",
        "period_end",
        "period_type",
        "period_label",
        "value",
        "unit",
        "statistic_classification",
        "status",
        "source_table_reference",
        "source_vintage",
        "original_value",
        "sample_size",
        "confidence_level",
        "uncertainty_lower",
        "uncertainty_upper",
        "uncertainty_meaning",
        "strata",
    ]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key, "") for key in fieldnames})
    return path


def test_curated_csv_json_ingestion_and_checksum_verification(
    isolated_data_root: Path,
) -> None:
    from app.health_burden.ingestion import HealthSnapshotIntegrityError
    from app.health_burden.providers.curated_table import (
        CuratedTableError,
        ingest_curated_health_table,
    )

    csv_path = _write_curated_csv(
        isolated_data_root / "msps.csv",
        [
            {
                "indicator_id": "msps-2024:tb-notified-cases",
                "geographic_unit_id": "mar-adm2-azilal",
                "geographic_name": "Azilal",
                "geography_type": "administrative",
                "country_iso2": "MA",
                "country_iso3": "MAR",
                "source_geography_code": "MAR-ADM2-96644757",
                "source_geography_code_system": "geoBoundaries MAR ADM2",
                "source_geography_level": "PROVINCE",
                "parent_geographic_unit_id": "mar-adm1-beni-mellal-khenifra",
                "boundary_reference": "MAR-ADM2-96644757",
                "period_start": "2024-01-01",
                "period_end": "2024-12-31",
                "period_type": "calendar_year",
                "period_label": "2024",
                "value": 214,
                "unit": "notified cases",
                "statistic_classification": "observed",
                "status": "available",
                "source_table_reference": "Sante en Chiffres 2024 VF, Tableau 81, p. 107",
                "source_vintage": "sante-en-chiffres-2024-vf",
            },
            {
                "indicator_id": "msps-2024:measles-notified-cases",
                "geographic_unit_id": "mar-adm2-azilal",
                "geographic_name": "Azilal",
                "geography_type": "administrative",
                "country_iso2": "MA",
                "country_iso3": "MAR",
                "source_geography_code": "MAR-ADM2-96644757",
                "source_geography_code_system": "geoBoundaries MAR ADM2",
                "source_geography_level": "PROVINCE",
                "boundary_reference": "MAR-ADM2-96644757",
                "period_start": "2024-01-01",
                "period_end": "2024-12-31",
                "period_type": "calendar_year",
                "period_label": "2024",
                "value": 0,
                "unit": "notified cases",
                "statistic_classification": "observed",
                "status": "available",
                "source_table_reference": "Sante en Chiffres 2024 VF, Tableau 80, p. 106",
            },
            {
                "indicator_id": "msps-2024:meningitis-notified-cases",
                "geographic_unit_id": "mar-adm2-azilal",
                "geographic_name": "Azilal",
                "geography_type": "administrative",
                "country_iso2": "MA",
                "country_iso3": "MAR",
                "source_geography_code": "MAR-ADM2-96644757",
                "source_geography_code_system": "geoBoundaries MAR ADM2",
                "source_geography_level": "PROVINCE",
                "boundary_reference": "MAR-ADM2-96644757",
                "period_start": "2024-01-01",
                "period_end": "2024-12-31",
                "period_type": "calendar_year",
                "period_label": "2024",
                "value": "",
                "unit": "notified cases",
                "statistic_classification": "observed",
                "status": "missing",
                "source_table_reference": "Sante en Chiffres 2024 VF, Tableau 80, p. 106",
            },
        ],
    )
    msps_snap = ingest_curated_health_table(
        "morocco-azilal",
        "morocco-msps-sante-en-chiffres-2024",
        csv_path,
        extracted_at=EXTRACTED_AT,
    )
    assert msps_snap.quality_assessment.available_record_count == 2
    assert msps_snap.quality_assessment.missing_record_count == 1
    assert msps_snap.observations[1].value == 0.0
    assert msps_snap.observations[2].status == ObservationStatus.MISSING
    assert msps_snap.observations[2].value is None

    json_path = isolated_data_root / "enpsf.json"
    json_path.write_text(
        json.dumps(
            [
                {
                    "indicator_id": "enpsf-2018:diabetes-self-reported-prevalence-18plus",
                    "geographic_unit_id": "mar-adm1-beni-mellal-khenifra",
                    "geographic_name": "Béni Mellal-Khénifra",
                    "geography_type": "administrative",
                    "country_iso2": "MA",
                    "country_iso3": "MAR",
                    "source_geography_code": "MA-05",
                    "source_geography_code_system": "Morocco ADM1 Region",
                    "source_geography_level": "REGION",
                    "period_start": "2018-01-01",
                    "period_end": "2018-12-31",
                    "period_type": "survey_year",
                    "period_label": "2018",
                    "value": 5.0,
                    "unit": "percent (%)",
                    "statistic_classification": "estimated",
                    "status": "available",
                    "source_table_reference": "ENPSF-2018 Regional, Figure 3.3, p. 17",
                    "sample_size": 1080,
                    "confidence_level": 95.0,
                    "uncertainty_lower": 3.5,
                    "uncertainty_upper": 6.5,
                    "uncertainty_meaning": "Test survey interval",
                    "strata": "age=18+",
                }
            ]
        ),
        encoding="utf-8",
    )
    enpsf_snap = ingest_curated_health_table(
        "morocco-azilal",
        "morocco-enpsf-2018-regional",
        json_path,
        extracted_at=datetime(2026, 12, 2, tzinfo=UTC),
    )
    assert enpsf_snap.observations[0].sample_size == 1080
    assert enpsf_snap.observations[0].confidence_level == 95.0
    assert enpsf_snap.observations[0].statistic_classification == StatisticClassification.ESTIMATED

    paths = ingestion.snapshot_paths("morocco-azilal")
    assert len(paths) == 2

    # Tamper with one persisted snapshot and confirm checksum rejection.
    msps_file = ingestion.snapshot_paths(
        "morocco-azilal", "morocco-msps-sante-en-chiffres-2024"
    )[0]
    msps_file.write_text(msps_file.read_text(encoding="utf-8") + " ", encoding="utf-8")
    with pytest.raises(HealthSnapshotIntegrityError, match="SHA-256"):
        ingestion.load_snapshot(msps_file)

    # Unregistered sources are rejected.
    with pytest.raises(CuratedTableError, match="unregistered"):
        ingest_curated_health_table("morocco-azilal", "unknown-source", csv_path)


def test_curated_rejects_duplicates_and_unsupported_geography_level(
    isolated_data_root: Path,
) -> None:
    from app.health_burden.providers.curated_table import (
        CuratedTableError,
        parse_curated_health_records,
    )

    row = {
        "indicator_id": "enpsf-2018:diabetes-self-reported-prevalence-18plus",
        "geographic_unit_id": "mar-adm2-azilal",
        "geographic_name": "Azilal",
        "geography_type": "administrative",
        "country_iso2": "MA",
        "country_iso3": "MAR",
        "source_geography_code": "MAR-ADM2-96644757",
        "source_geography_code_system": "geoBoundaries MAR ADM2",
        "source_geography_level": "PROVINCE",
        "period_start": "2018-01-01",
        "period_end": "2018-12-31",
        "period_type": "survey_year",
        "period_label": "2018",
        "value": 5.0,
        "unit": "percent (%)",
        "statistic_classification": "estimated",
        "status": "available",
        "source_table_reference": "ENPSF-2018 Regional, Figure 3.3, p. 17",
    }
    with pytest.raises(CuratedTableError, match="unsupported"):
        parse_curated_health_records([row], "morocco-enpsf-2018-regional", EXTRACTED_AT)

    valid_row = dict(row)
    valid_row["geographic_unit_id"] = "mar-adm1-beni-mellal-khenifra"
    valid_row["geographic_name"] = "Béni Mellal-Khénifra"
    valid_row["source_geography_level"] = "REGION"
    with pytest.raises(CuratedTableError, match="duplicate"):
        parse_curated_health_records(
            [valid_row, dict(valid_row)],
            "morocco-enpsf-2018-regional",
            EXTRACTED_AT,
        )


def test_context_separated_service_and_api_isolate_scopes(
    isolated_data_root: Path,
) -> None:
    from app.health_burden.providers.curated_table import ingest_curated_health_table
    from app.health_burden.service import get_health_burden_context

    _ingest_fixture_snapshot()
    csv_path = _write_curated_csv(
        isolated_data_root / "multi_scope.csv",
        [
            {
                "indicator_id": "msps-2024:tb-notified-cases",
                "geographic_unit_id": "mar-adm2-azilal",
                "geographic_name": "Azilal",
                "geography_type": "administrative",
                "country_iso2": "MA",
                "country_iso3": "MAR",
                "source_geography_code": "MAR-ADM2-96644757",
                "source_geography_code_system": "geoBoundaries MAR ADM2",
                "source_geography_level": "PROVINCE",
                "boundary_reference": "MAR-ADM2-96644757",
                "period_start": "2024-01-01",
                "period_end": "2024-12-31",
                "period_type": "calendar_year",
                "period_label": "2024",
                "value": 214,
                "unit": "notified cases",
                "statistic_classification": "observed",
                "status": "available",
                "source_table_reference": "Tableau 81, p. 107",
            },
            {
                "indicator_id": "msps-2024:tb-notified-cases",
                "geographic_unit_id": "mar-adm1-beni-mellal-khenifra",
                "geographic_name": "Béni Mellal-Khénifra",
                "geography_type": "administrative",
                "country_iso2": "MA",
                "country_iso3": "MAR",
                "source_geography_code": "MA-05",
                "source_geography_code_system": "Morocco ADM1 Region",
                "source_geography_level": "REGION",
                "period_start": "2024-01-01",
                "period_end": "2024-12-31",
                "period_type": "calendar_year",
                "period_label": "2024",
                "value": 1456,
                "unit": "notified cases",
                "statistic_classification": "observed",
                "status": "available",
                "source_table_reference": "Tableau 81, p. 107",
            },
        ],
    )
    ingest_curated_health_table(
        "morocco-azilal",
        "morocco-msps-sante-en-chiffres-2024",
        csv_path,
        extracted_at=EXTRACTED_AT,
    )

    # Exact-area query returns only Azilal provincial observation.
    exact = get_health_burden_observations(study_area_id="morocco-azilal")
    assert exact.total_count == 1
    assert exact.observations[0].geographic_unit.source_geography_level == "PROVINCE"
    assert exact.observations[0].value == 214.0

    # Context query separates Azilal, Beni Mellal-Khenifra, and Morocco.
    ctx = get_health_burden_context(study_area_id="morocco-azilal")
    assert len(ctx.study_area_observations) == 1
    assert len(ctx.parent_region_observations) == 1
    assert len(ctx.country_observations) == 2
    assert ctx.parent_region_observations[0].value == 1456.0
    assert ctx.country_observations[0].statistic_classification == StatisticClassification.MODELED

    with TestClient(app) as client:
        response = client.get(
            "/api/health-burden/context",
            params={"study_area_id": "morocco-azilal"},
        )
    assert response.status_code == 200
    body = response.json()
    assert len(body["study_area_observations"]) == 1
    assert len(body["parent_region_observations"]) == 1
    assert len(body["country_observations"]) == 2

