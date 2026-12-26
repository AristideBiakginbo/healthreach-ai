"""Tests for M2.5 temporal trends, agent tool contracts, and /health-burden UI."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from tests.test_health_burden import _record, _write_curated_csv

from app.data_engineering import storage
from app.health_burden import ingestion
from app.health_burden.agent_tools import HEALTH_AGENT_TOOLS, invoke_agent_tool
from app.health_burden.catalog import WHO_TB_INCIDENCE_INDICATOR_ID
from app.health_burden.providers.curated_table import ingest_curated_health_table
from app.health_burden.providers.who_gho import parse_who_gho_records
from app.health_burden.schemas import (
    GeographyType,
    ServiceAvailability,
)
from app.health_burden.service import analyze_health_burden_trend
from app.main import app

EXTRACTED_AT = datetime(2026, 12, 1, tzinfo=UTC)


@pytest.fixture
def m25_data_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(storage, "DATA_ROOT", tmp_path)
    meta_dir = tmp_path / "metadata"
    meta_dir.mkdir()
    project_meta = Path(__file__).parents[1] / "data" / "metadata"
    (meta_dir / "study_areas.json").write_text(
        (project_meta / "study_areas.json").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    (meta_dir / "health_burden_catalog.json").write_text(
        (project_meta / "health_burden_catalog.json").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    return tmp_path


def _ingest_who_series(
    rows: list[dict[str, object]],
) -> None:
    ingestion.ingest_who_tb_incidence(
        context_study_area_id="morocco-azilal",
        country_iso3="MAR",
        extracted_at=EXTRACTED_AT,
        fetcher=lambda _c, _t, ext: parse_who_gho_records(rows, "MAR", ext),
    )


def test_valid_temporal_trend_and_api_endpoint(m25_data_root: Path) -> None:
    _ingest_who_series(
        [
            _record(2022, value=100.0, low=80.0, high=120.0),
            _record(2023, value=95.0, low=76.0, high=114.0),
            _record(2024, value=90.0, low=72.0, high=108.0),
        ]
    )

    trend = analyze_health_burden_trend(
        country_iso2="MA",
        indicator_id=WHO_TB_INCIDENCE_INDICATOR_ID,
    )
    assert trend.status == ServiceAvailability.AVAILABLE
    assert trend.start_period == "2022"
    assert trend.end_period == "2024"
    assert trend.absolute_change == pytest.approx(-10.0)
    assert trend.percent_change == pytest.approx(-10.0)
    assert len(trend.points) == 3
    assert trend.points[0].uncertainty is not None
    assert trend.points[0].uncertainty.lower == pytest.approx(80.0)

    with TestClient(app) as client:
        response = client.get(
            "/api/health-burden/trends",
            params={"country_iso2": "MA", "indicator_id": WHO_TB_INCIDENCE_INDICATOR_ID},
        )
    assert response.status_code == 200
    assert response.json()["status"] == "available"
    assert response.json()["absolute_change"] == pytest.approx(-10.0)


def test_trend_rejects_gaps_missing_values_and_vintage_mismatch(
    m25_data_root: Path,
) -> None:
    # Gap year (2023 missing between 2022 and 2024) -> rejected without interpolation.
    _ingest_who_series(
        [
            _record(2022, value=100.0, low=80.0, high=120.0),
            _record(2024, value=90.0, low=72.0, high=108.0),
        ]
    )
    gap_trend = analyze_health_burden_trend(country_iso2="MA")
    assert gap_trend.status == ServiceAvailability.INSUFFICIENT_DATA
    assert "Missing calendar year" in (gap_trend.reason or "")

    # Non-available (missing) value in consecutive series -> rejected.
    ingestion.ingest_who_tb_incidence(
        context_study_area_id="morocco-azilal",
        country_iso3="MAR",
        extracted_at=datetime(2026, 12, 2, tzinfo=UTC),
        fetcher=lambda _c, _t, ext: parse_who_gho_records(
            [
                _record(2022, value=100.0, low=80.0, high=120.0),
                _record(2023, value=None, low=None, high=None),
                _record(2024, value=90.0, low=72.0, high=108.0),
            ],
            "MAR",
            ext,
        ),
    )
    missing_trend = analyze_health_burden_trend(country_iso2="MA")
    assert missing_trend.status == ServiceAvailability.INSUFFICIENT_DATA
    assert "non-available" in (missing_trend.reason or "").lower()

    # Different source_vintage across years -> rejected by comparability check.
    r1 = _record(2022, value=100.0, low=80.0, high=120.0)
    r2 = _record(2023, value=95.0, low=76.0, high=114.0)
    r2["Date"] = "2025-01-01T00:00:00+00:00"
    ingestion.ingest_who_tb_incidence(
        context_study_area_id="morocco-azilal",
        country_iso3="MAR",
        extracted_at=datetime(2026, 12, 3, tzinfo=UTC),
        fetcher=lambda _c, _t, ext: parse_who_gho_records([r1, r2], "MAR", ext),
    )
    vintage_trend = analyze_health_burden_trend(country_iso2="MA")
    assert vintage_trend.status == ServiceAvailability.INSUFFICIENT_DATA
    assert "comparable" in (vintage_trend.reason or "").lower()


def test_agent_tool_contracts_are_deterministic_and_read_only(
    m25_data_root: Path,
) -> None:
    assert all(spec.read_only for spec in HEALTH_AGENT_TOOLS.values())
    assert "combine_health_burden_and_accessibility" in HEALTH_AGENT_TOOLS
    assert "analyze_health_burden_trend" in HEALTH_AGENT_TOOLS

    _ingest_who_series(
        [
            _record(2023, value=95.0, low=76.0, high=114.0),
            _record(2024, value=90.0, low=72.0, high=108.0),
        ]
    )
    csv_path = _write_curated_csv(
        m25_data_root / "azilal_tb.csv",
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
            }
        ],
    )
    ingest_curated_health_table(
        "morocco-azilal",
        "morocco-msps-sante-en-chiffres-2024",
        csv_path,
        extracted_at=EXTRACTED_AT,
    )

    indicators = invoke_agent_tool("list_available_health_indicators", country_iso2="MA")
    assert indicators.model_dump()["status"] == "available"

    by_level = invoke_agent_tool(
        "get_health_burden_observations_by_level",
        study_area_id="morocco-azilal",
    )
    assert len(by_level.model_dump()["study_area_observations"]) == 1
    assert len(by_level.model_dump()["country_observations"]) == 2

    explained = invoke_agent_tool(
        "explain_observation_provenance_and_uncertainty",
        country_iso2="MA",
        indicator_id=WHO_TB_INCIDENCE_INDICATOR_ID,
        geography_type=GeographyType.COUNTRY,
        year=2024,
    )
    assert explained.model_dump()["statistic_classification"] == "modeled"
    assert "72.0" in (explained.model_dump()["uncertainty_summary"] or "")

    # Combined tool reports partial context cleanly when accessibility is absent.
    combined = invoke_agent_tool(
        "combine_health_burden_and_accessibility",
        study_area_id="morocco-azilal",
    )
    assert combined.model_dump()["status"] == "insufficient_data"
    assert combined.model_dump()["accessibility"]["status"] == "unavailable"
    assert combined.model_dump()["health_burden"]["status"] == "available"

    with pytest.raises(KeyError):
        invoke_agent_tool("nonexistent_tool")


def test_health_burden_ui_page_isolates_levels_and_renders_safeguards(
    m25_data_root: Path,
) -> None:
    _ingest_who_series(
        [
            _record(2023, value=95.0, low=76.0, high=114.0),
            _record(2024, value=90.0, low=72.0, high=108.0),
        ]
    )
    msps_csv = _write_curated_csv(
        m25_data_root / "msps_ui.csv",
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
            }
        ],
    )
    ingest_curated_health_table(
        "morocco-azilal",
        "morocco-msps-sante-en-chiffres-2024",
        msps_csv,
        extracted_at=EXTRACTED_AT,
    )
    enpsf_json = m25_data_root / "enpsf_ui.json"
    enpsf_json.write_text(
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
                    "source_table_reference": "Figure 3.3, p. 17",
                    "sample_size": 1080,
                }
            ]
        ),
        encoding="utf-8",
    )
    ingest_curated_health_table(
        "morocco-azilal",
        "morocco-enpsf-2018-regional",
        enpsf_json,
        extracted_at=datetime(2026, 12, 2, tzinfo=UTC),
    )

    with TestClient(app) as client:
        study_page = client.get("/health-burden?study_area_id=morocco-azilal&level=study_area")
        region_page = client.get("/health-burden?study_area_id=morocco-azilal&level=parent_region")
        country_page = client.get("/health-burden?study_area_id=morocco-azilal&level=country")
        empty_page = client.get(
            "/health-burden?study_area_id=synthetic-global-demo&level=study_area"
        )

    assert study_page.status_code == 200
    assert "Health Burden Intelligence" in study_page.text
    assert "214" in study_page.text
    assert "Tableau 82 hypertension, Tableau 83 diabetes" in study_page.text
    # Regional ENPSF percentage must NOT appear on Study Area level.
    assert "Figure 3.3, p. 17" not in study_page.text

    assert region_page.status_code == 200
    assert "1,080 households" in region_page.text
    assert "NOT province-level measurements" in region_page.text
    assert "Figure 3.3, p. 17" in region_page.text

    assert country_page.status_code == 200
    assert "Validated temporal trend" in country_page.text
    assert "90.0" in country_page.text

    assert empty_page.status_code == 200
    assert "No observations available for Study Area." in empty_page.text


def test_map_page_renders_non_downscaled_health_burden_context() -> None:
    with TestClient(app) as client:
        response = client.get("/map?study_area_id=morocco-azilal")

    assert response.status_code == 200
    assert "Health burden context (non-downscaled)" in response.text
    assert "Open Health Burden Workspace" in response.text
