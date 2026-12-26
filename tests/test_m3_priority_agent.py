"""Unit, integration, and regression tests for M3 Priority, Agent, and UI."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime
from pathlib import Path
from urllib.error import URLError

import geopandas as gpd
import pytest
from fastapi.testclient import TestClient
from shapely.geometry import Point, Polygon
from tests.test_health_burden import _record, _write_curated_csv

from app.agent import llm_adapter
from app.agent.orchestrator import reset_session, run_agent_turn
from app.agent.registry import AGENT_TOOL_REGISTRY, dispatch_agent_tool
from app.agent.schemas import AgentChatRequest, AgentIntent, AgentOperatingMode
from app.auth.models import Principal
from app.auth.store import (
    count_users,
    create_agent_session,
    get_first_user,
    initialize_auth_store,
    provision_first_administrator,
)
from app.data_engineering import storage
from app.data_engineering.schemas import (
    DataClassification,
    DatasetCatalogRecord,
    DatasetStatus,
    ValidationStatus,
)
from app.domain.study_area import DataAvailability, StudyArea
from app.geospatial.configuration import resolve_accessibility_configuration
from app.geospatial.network import AuthoritativeGraphCRSDeclaration
from app.geospatial.service import source_checksums
from app.health_burden import catalog as health_burden_catalog
from app.health_burden import ingestion
from app.health_burden.providers.curated_table import ingest_curated_health_table
from app.health_burden.providers.who_gho import parse_who_gho_records
from app.health_burden.schemas import (
    GeographicUnit,
    GeographyType,
    HealthObservation,
    ObservationStatus,
    ReportingPeriod,
    StatisticClassification,
)
from app.health_burden.schemas import ValidationStatus as HealthValidationStatus
from app.health_burden.service import observation_matches_study_area
from app.main import app
from app.priority.engine import analyze_priority_sensitivity, compute_health_priority
from app.priority.schemas import DimensionStatus, HealthPriorityRequest, PriorityWeights

EXTRACTED_AT = datetime(2026, 12, 1, tzinfo=UTC)


def _setup_m3_area(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    study_area_id: str = "pilot-area",
    country_name: str = "Exampleland",
    iso_code: str = "KE",
    iso3: str = "KEN",
    region: str = "Kisumu",
    parent_region: str = "Nyanza",
    include_capacity: bool = False,
    stale_accessibility: bool = False,
    include_accessibility: bool = True,
) -> Path:
    monkeypatch.setenv("AUTH_DATABASE_PATH", str(tmp_path / "auth.sqlite3"))
    from app.config import get_settings

    get_settings.cache_clear()
    initialize_auth_store()
    monkeypatch.setattr(storage, "DATA_ROOT", tmp_path)
    meta_dir = tmp_path / "metadata"
    meta_dir.mkdir(parents=True, exist_ok=True)
    project_meta = Path(__file__).parents[1] / "data" / "metadata"
    (meta_dir / "health_burden_catalog.json").write_text(
        (project_meta / "health_burden_catalog.json").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    if count_users() == 0:
        provision_first_administrator(
            email="admin@example.test",
            display_name="Test Administrator",
            password="test-password-123",
        )

    area = StudyArea(
        study_area_id=study_area_id,
        country_name=country_name,
        iso_country_code=iso_code,
        administrative_region=region,
        parent_administrative_region=parent_region,
        administrative_level=2,
        geographic_boundary_reference=f"{iso3}-ADM2-1",
        projected_crs="EPSG:32636",
        travel_mode="driving",
        accessibility_thresholds_minutes=(15, 30, 60),
        population_reference_year=2025,
        data_availability=DataAvailability.VALIDATED,
    )
    (meta_dir / "study_areas.json").write_text(
        json.dumps([area.model_dump(mode="json")]),
        encoding="utf-8",
    )
    if count_users() == 0:
        provision_first_administrator(
            email="admin@example.test",
            display_name="Test Administrator",
            password="test-password-123",
        )

    area_dir = tmp_path / "processed" / study_area_id
    area_dir.mkdir(parents=True)
    gpd.GeoDataFrame(
        {"name": [region]},
        geometry=[Polygon([(34.5, -0.2), (35.0, -0.2), (35.0, 0.2), (34.5, 0.2)])],
        crs="EPSG:4326",
    ).to_file(area_dir / "administrative.geojson", driver="GeoJSON")

    fac_data: dict[str, object] = {
        "name": ["District Hospital", "Rural Clinic"],
        "facility_type": ["hospital", "clinic"],
    }
    if include_capacity:
        fac_data["capacity"] = [40, 20]
    gpd.GeoDataFrame(
        fac_data,
        geometry=[Point(34.7, 0.0), Point(34.8, 0.1)],
        crs="EPSG:4326",
    ).to_file(area_dir / "facilities.geojson", driver="GeoJSON")

    (area_dir / "population.tif").write_bytes(b"raster-fixture")
    (area_dir / "roads.graphml").write_bytes(b"graph-fixture")
    checksums = source_checksums(area_dir)

    catalog_records = [
        DatasetCatalogRecord(
            dataset_id=f"{study_area_id}-facilities",
            study_area_id=study_area_id,
            dataset_name="Facilities",
            source_organization="Test",
            classification=DataClassification.REAL,
            availability_status=DatasetStatus.VALIDATED,
            validation_status=ValidationStatus.VALIDATED,
        ),
        DatasetCatalogRecord(
            dataset_id=f"{study_area_id}-roads",
            study_area_id=study_area_id,
            dataset_name="Roads",
            source_organization="Test",
            data_format="GRAPHML",
            crs="EPSG:4326",
            file_checksum=f"sha256:{checksums['roads.graphml']}",
            classification=DataClassification.REAL,
            availability_status=DatasetStatus.VALIDATED,
            validation_status=ValidationStatus.VALIDATED,
        ),
    ]
    (meta_dir / "catalog.json").write_text(
        json.dumps([r.model_dump(mode="json") for r in catalog_records]),
        encoding="utf-8",
    )

    config = resolve_accessibility_configuration(area)
    if include_accessibility:
        saved_checksums = dict(checksums)
        if stale_accessibility:
            saved_checksums["roads.graphml"] = "0" * 64
        analysis_id = "a" * 24
        (area_dir / "accessibility-analysis.json").write_text(
            json.dumps(
                {
                    "analysis_id": analysis_id,
                    "study_area_id": study_area_id,
                    "created_at": "2026-12-22T12:00:00+00:00",
                    "algorithm_version": "healthreach-accessibility-v3",
                    "data_classification": "real",
                    "dataset_checksums": saved_checksums,
                    "parameters": {
                        "threshold_minutes": [15, 30, 60],
                        "road_graph_source_crs": "EPSG:4326",
                        "road_graph_crs_provenance": (
                            f"validated_catalog:{study_area_id}-roads:"
                            f"sha256:{checksums['roads.graphml']}"
                        ),
                        "configuration_fingerprint": config.fingerprint,
                    },
                }
            ),
            encoding="utf-8",
        )
        (area_dir / "accessibility-summary.json").write_text(
            json.dumps(
                {
                    "analysis_id": analysis_id,
                    "demand_cell_count": 100,
                    "total_valid_population": 250_000.0,
                    "selected_mapped_facility_count": 2,
                    "coverage": [
                        {
                            "threshold_min": 30,
                            "total_valid_population": 250_000.0,
                            "covered_population": 100_000.0,
                            "coverage_percent": 40.0,
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )

    csv_path = _write_curated_csv(
        tmp_path / "local_burden.csv",
        [
            {
                "indicator_id": "msps-2024:tb-notified-cases",
                "geographic_unit_id": f"{iso_code.lower()}-adm2-{region.lower()}",
                "geographic_name": region,
                "geography_type": "administrative",
                "country_iso2": iso_code,
                "country_iso3": iso3,
                "source_geography_code": f"{iso3}-ADM2-1",
                "source_geography_code_system": "Test ADM2",
                "source_geography_level": "PROVINCE",
                "boundary_reference": f"{iso3}-ADM2-1",
                "period_start": "2024-01-01",
                "period_end": "2024-12-31",
                "period_type": "calendar_year",
                "period_label": "2024",
                "value": 250,
                "unit": "notified cases",
                "statistic_classification": "observed",
                "status": "available",
                "source_table_reference": "National Bulletin Table 1",
            }
        ],
    )
    ingest_curated_health_table(
        study_area_id,
        "morocco-msps-sante-en-chiffres-2024",
        csv_path,
        extracted_at=EXTRACTED_AT,
    )
    ingestion.ingest_who_tb_incidence(
        context_study_area_id=study_area_id,
        country_iso3=iso3,
        extracted_at=EXTRACTED_AT,
        fetcher=lambda c, _t, ext: parse_who_gho_records(
            [_record(2023, value=120.0, low=95.0, high=145.0, country=c),
             _record(2024, value=115.0, low=90.0, high=140.0, country=c)],
            c,
            ext,
        ),
    )

    # Also patch authoritative_road_graph_crs so freshness check uses fixture catalog.
    decl = AuthoritativeGraphCRSDeclaration(
        crs="EPSG:4326",
        study_area_id=study_area_id,
        dataset_id=f"{study_area_id}-roads",
        source_organization="Test",
        source_url="https://example.test",
        data_format="GRAPHML",
        availability_status="validated",
        validation_status="validated",
        file_checksum=f"sha256:{checksums['roads.graphml']}",
        verified_checksum=f"sha256:{checksums['roads.graphml']}",
    )
    monkeypatch.setattr(
        "app.geospatial.service.authoritative_road_graph_crs",
        lambda sid, chk: (
            decl
            if sid == study_area_id and chk == checksums["roads.graphml"]
            else None
        ),
    )
    return area_dir


def _test_principal() -> Principal:
    user = get_first_user()
    return Principal(
        user_id=user.user_id,
        email=user.email,
        display_name=user.display_name,
        organization_id=user.organization_id,
        organization_name=user.organization_name,
        role=user.role,
    )


def test_priority_complete_partial_and_strict_mode(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Complete inputs (including verified capacity) on an international (Kenya) study area.
    _setup_m3_area(tmp_path, monkeypatch, include_capacity=True)
    complete = compute_health_priority(
        HealthPriorityRequest(study_area_id="pilot-area", threshold_minutes=30)
    )
    assert complete.is_complete_score is True
    assert complete.is_partial_score is False
    assert complete.missing_dimensions == ()
    assert complete.overall_score is not None
    assert complete.geographic_entity == "Kisumu"

    # Reproducibility check.
    again = compute_health_priority(
        HealthPriorityRequest(study_area_id="pilot-area", threshold_minutes=30)
    )
    assert again.overall_score == complete.overall_score

    # Missing capacity -> partial score when allow_partial=True, unavailable when False.
    _setup_m3_area(tmp_path / "no_cap", monkeypatch, include_capacity=False)
    partial = compute_health_priority(
        HealthPriorityRequest(study_area_id="pilot-area", threshold_minutes=30, allow_partial=True)
    )
    assert partial.is_partial_score is True
    assert partial.missing_dimensions == ("capacity_deficit",)
    assert partial.overall_score is not None

    strict = compute_health_priority(
        HealthPriorityRequest(study_area_id="pilot-area", threshold_minutes=30, allow_partial=False)
    )
    assert strict.overall_score is None
    assert strict.is_complete_score is False
    assert "capacity_deficit" in (strict.reason or "")


def test_priority_rejects_stale_accessibility_and_supports_custom_weights(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _setup_m3_area(tmp_path, monkeypatch, stale_accessibility=True)
    res = compute_health_priority(
        HealthPriorityRequest(
            study_area_id="pilot-area",
            threshold_minutes=30,
            weights=PriorityWeights(
                health_burden=0.60,
                population_exposure=0.10,
                accessibility_gap=0.20,
                capacity_deficit=0.10,
            ),
        )
    )
    dims = {d.dimension_id: d for d in res.dimensions}
    assert dims["accessibility_gap"].status == DimensionStatus.STALE
    assert dims["population_exposure"].status == DimensionStatus.STALE
    assert dims["health_burden"].status == DimensionStatus.AVAILABLE
    assert res.is_partial_score is True

    sensitivity = analyze_priority_sensitivity(
        HealthPriorityRequest(
            study_area_id="pilot-area",
            threshold_minutes=30,
            weights=PriorityWeights(),
        )
    )
    assert len(sensitivity.scenarios) == 3
    assert all(
        scenario.missing_dimensions
        for scenario in sensitivity.scenarios
    )


def test_agent_orchestrator_deterministic_and_llm_fallback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _setup_m3_area(tmp_path, monkeypatch, include_capacity=False)
    principal = _test_principal()
    session_id = create_agent_session(principal)
    reset_session(session_id, principal)

    assert "assess_health_priority" in AGENT_TOOL_REGISTRY
    assert "list_persisted_optimization_solutions" in AGENT_TOOL_REGISTRY

    # 1. Priority question
    r1 = run_agent_turn(
        AgentChatRequest(
            message="Which areas in Kisumu should be investigated as priorities?",
            session_id=session_id,
        ),
        principal,
    )
    assert r1.operating_mode == AgentOperatingMode.DETERMINISTIC
    assert r1.intent == AgentIntent.PRIORITY_ASSESSMENT
    assert r1.study_area_id == "pilot-area"
    assert any(tc.tool_name == "assess_health_priority" for tc in r1.tool_calls)
    assert "Kisumu" in r1.answer

    # 2. Follow-up remembers study_area_id in session memory
    r2 = run_agent_turn(
        AgentChatRequest(
            message="What are the main limitations of this assessment?",
            session_id=session_id,
        ),
        principal,
    )
    assert r2.study_area_id == "pilot-area"
    assert r2.intent == AgentIntent.LIMITATIONS_AND_RELIABILITY
    assert "capacity" in r2.answer.casefold()

    # 3. Simulated LLM failure falls back cleanly to deterministic mode
    monkeypatch.setenv("AGENT_LLM_BASE_URL", "https://example.invalid/v1")
    monkeypatch.setenv("AGENT_LLM_API_KEY", "test-key")
    monkeypatch.setenv("AGENT_LLM_MODEL", "test-model")
    from app.config import get_settings

    get_settings.cache_clear()
    monkeypatch.setattr(
        llm_adapter,
        "urlopen",
        lambda *_a, **_kw: (_ for _ in ()).throw(URLError("offline")),
    )
    r3 = run_agent_turn(
        AgentChatRequest(
            message="What would change with a different priority weighting scenario?",
            session_id=session_id,
        ),
        principal,
    )
    assert r3.operating_mode == AgentOperatingMode.DETERMINISTIC
    assert r3.fallback_notice is not None
    assert "unavailable" in r3.fallback_notice.casefold()
    get_settings.cache_clear()

    # 4. Direct registry dispatch
    details = dispatch_agent_tool(
        "get_study_area_details",
        principal=principal,
        study_area_id="pilot-area",
    )
    assert details.model_dump()["iso_country_code"] == "KE"


def test_llm_answer_cannot_add_unsupported_numeric_facts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("AGENT_LLM_BASE_URL", "https://example.test/v1")
    monkeypatch.setenv("AGENT_LLM_API_KEY", "test-key")
    monkeypatch.setenv("AGENT_LLM_MODEL", "test-model")
    from app.config import get_settings

    get_settings.cache_clear()

    class _Response:
        def __enter__(self) -> _Response:
            return self

        def __exit__(self, *_args: object) -> None:
            return None

        def read(self, *_args: object) -> bytes:
            return json.dumps(
                {"choices": [{"message": {"content": "The unsupported score is 99.0/100."}}]}
            ).encode("utf-8")

    monkeypatch.setattr(llm_adapter, "urlopen", lambda *_args, **_kwargs: _Response())
    answer, fallback = llm_adapter.synthesize_with_optional_llm(
        user_question="What is the score?",
        deterministic_summary="The deterministic priority score is 76.2/100.",
        evidence_json='{"score": 76.2}',
    )
    assert answer is None
    assert fallback is not None
    assert "unsupported numeric facts" in fallback
    get_settings.cache_clear()


def test_m3_api_and_ui_routes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _setup_m3_area(tmp_path, monkeypatch, include_capacity=False)

    with TestClient(app) as client:
        login = client.post(
            "/api/auth/login",
            json={"email": "admin@example.test", "password": "test-password-123"},
        )
        assert login.status_code == 200
        csrf = login.json()["csrf_token"]
        client.headers["X-CSRF-Token"] = csrf
        pr_get = client.get("/api/priority/assess", params={"study_area_id": "pilot-area"})
        pr_post = client.post(
            "/api/priority/assess",
            json={"study_area_id": "pilot-area", "threshold_minutes": 30, "allow_partial": False},
        )
        pr_sensitivity = client.get(
            "/api/priority/sensitivity",
            params={"study_area_id": "pilot-area", "threshold_minutes": 30},
        )
        ag_status = client.get("/api/agent/status")
        ag_tools = client.get("/api/agent/tools")
        ag_chat = client.post(
            "/api/agent/chat",
            json={
                "message": "What health indicators are available?",
                "study_area_id": "pilot-area",
            },
        )
        ag_reset = client.post("/api/agent/reset")
        ui_priority = client.get("/health-priority?study_area_id=pilot-area")
        ui_assistant = client.get("/assistant?study_area_id=pilot-area")
        ui_map = client.get("/map?study_area_id=pilot-area")

    assert pr_get.status_code == 200
    assert pr_get.json()["is_partial_score"] is True
    assert pr_post.status_code == 200
    assert pr_post.json()["overall_score"] is None
    assert pr_sensitivity.status_code == 200
    assert len(pr_sensitivity.json()["scenarios"]) == 3

    assert ag_status.status_code == 200
    assert ag_status.json()["operating_mode"] == "deterministic"
    assert ag_tools.status_code == 200
    assert len(ag_tools.json()) >= 14
    assert ag_chat.status_code == 200
    assert ag_chat.json()["intent"] == "indicators_list"
    assert ag_reset.status_code == 200

    assert ui_priority.status_code == 200
    assert "Health Priority Intelligence" in ui_priority.text
    assert ui_assistant.status_code == 200
    assert "AI Healthcare Intelligence Assistant" in ui_assistant.text
    assert ui_map.status_code == 200
    assert "Health priority index" in ui_map.text


def _test_observation(
    *,
    boundary_reference: str | None,
    geography_level: str = "ADM2",
    geography_type: GeographyType = GeographyType.ADMINISTRATIVE,
) -> HealthObservation:
    geographic_unit = GeographicUnit(
        geographic_unit_id="test-adm2-district",
        name="Test District",
        geography_type=geography_type,
        country_iso2="KE",
        country_iso3="KEN",
        source_geography_code="KEN-ADM2-TEST",
        source_geography_code_system="Synthetic test boundaries",
        source_geography_level=geography_level,
        boundary_reference=boundary_reference,
    )
    return HealthObservation(
        observation_id="synthetic:test-observation",
        indicator_id="test-catalog:district-count",
        condition_id="test-condition",
        geographic_unit=geographic_unit,
        period=ReportingPeriod(
            start_date=date(2025, 1, 1),
            end_date=date(2025, 12, 31),
            period_type="calendar_year",
            label="2025",
        ),
        value=12,
        unit="synthetic cases",
        numerator_semantics="Synthetic observed count.",
        denominator_semantics="Absolute synthetic count.",
        statistic_classification=StatisticClassification.OBSERVED,
        source_dataset_id="synthetic-test-source",
        extracted_at=EXTRACTED_AT,
        status=ObservationStatus.AVAILABLE,
        validation_status=HealthValidationStatus.VALID,
    )


def test_exact_geographic_boundary_matching_is_explicit(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _setup_m3_area(tmp_path, monkeypatch)

    exact = _test_observation(boundary_reference="KEN-ADM2-1")
    area = StudyArea(
        study_area_id="pilot-area",
        country_name="Exampleland",
        iso_country_code="KE",
        administrative_region="Kisumu",
        administrative_level=2,
        geographic_boundary_reference="KEN-ADM2-1",
    )

    assert observation_matches_study_area(exact, area.study_area_id)

    missing = _test_observation(boundary_reference=None)
    mismatch = _test_observation(boundary_reference="KEN-ADM2-OTHER")
    parent_region = _test_observation(
        boundary_reference=None,
        geography_level="REGION",
    )

    assert observation_matches_study_area(missing, area.study_area_id) is False
    assert observation_matches_study_area(mismatch, area.study_area_id) is False
    assert observation_matches_study_area(parent_region, area.study_area_id) is False


def test_international_agent_context_is_dynamic(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(storage, "DATA_ROOT", tmp_path)
    monkeypatch.setattr(health_burden_catalog, "DATA_ROOT", tmp_path)
    monkeypatch.setenv("AUTH_DATABASE_PATH", str(tmp_path / "auth.sqlite3"))
    from app.config import get_settings

    get_settings.cache_clear()
    initialize_auth_store()
    meta_dir = tmp_path / "metadata"
    meta_dir.mkdir()

    area = StudyArea(
        study_area_id="north-district",
        country_name="Testland",
        iso_country_code="KE",
        administrative_region="North District",
        parent_administrative_region="North Province",
        administrative_level=3,
        geographic_boundary_reference="KEN-ADM3-NORTH",
        projected_crs="EPSG:32636",
        travel_mode="walking",
        data_availability=DataAvailability.VALIDATED,
    )
    (meta_dir / "study_areas.json").write_text(
        json.dumps([area.model_dump(mode="json")]),
        encoding="utf-8",
    )
    (meta_dir / "catalog.json").write_text("[]", encoding="utf-8")
    (meta_dir / "health_burden_catalog.json").write_text(
        json.dumps(
            {
                "conditions": [
                    {
                        "condition_id": "synthetic-condition",
                        "preferred_label": "Synthetic condition",
                        "coding_system": "Synthetic test coding",
                        "code": "TEST",
                        "synonyms": [],
                    }
                ],
                "indicators": [
                    {
                        "indicator_id": "test-catalog:district-count",
                        "source_indicator_code": "TEST-DISTRICT-COUNT",
                        "name": "Synthetic district notified cases",
                        "condition_id": "synthetic-condition",
                        "measure_type": "case_count",
                        "unit": "synthetic cases",
                        "numerator_semantics": "Synthetic observed cases.",
                        "denominator_semantics": "Absolute synthetic case count.",
                        "statistic_classification": "observed",
                        "source_dataset_id": "synthetic-test-source",
                        "supported_geography_levels": ["ADM3"],
                        "methodology": "Synthetic test fixture only.",
                        "limitations": ["Synthetic fixture limitation."],
                    }
                ],
                "sources": [
                    {
                        "source_dataset_id": "synthetic-test-source",
                        "publisher": "Synthetic Test Publisher",
                        "product_name": "Synthetic District Register",
                        "source_url": "https://example.test/source",
                        "license_status": "unknown",
                        "license_notes": "Synthetic fixture; not a real source.",
                        "methodology": "Synthetic test metadata.",
                        "source_version_description": "Test version",
                        "geographic_coverage": "North District",
                        "known_limitations": ["Synthetic test data only."],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    csv_path = _write_curated_csv(
        tmp_path / "synthetic.csv",
        [
            {
                "indicator_id": "test-catalog:district-count",
                "geographic_unit_id": "ken-adm3-north",
                "geographic_name": "North District",
                "geography_type": "administrative",
                "country_iso2": "KE",
                "country_iso3": "KEN",
                "source_geography_code": "KEN-ADM3-NORTH",
                "source_geography_code_system": "Synthetic test boundaries",
                "source_geography_level": "ADM3",
                "boundary_reference": "KEN-ADM3-NORTH",
                "period_start": "2025-01-01",
                "period_end": "2025-12-31",
                "period_type": "calendar_year",
                "period_label": "2025",
                "value": 12,
                "unit": "synthetic cases",
                "statistic_classification": "observed",
                "status": "available",
                "source_table_reference": "Synthetic district fixture",
            }
        ],
    )
    ingest_curated_health_table(
        "north-district",
        "synthetic-test-source",
        csv_path,
        extracted_at=EXTRACTED_AT,
    )

    principal = _test_principal()
    session_id = create_agent_session(principal)
    response = run_agent_turn(
        AgentChatRequest(
            message="What health indicators are available?",
            session_id=session_id,
            study_area_id="north-district",
        ),
        principal,
    )

    assert response.study_area_id == "north-district"
    assert "North District" in response.answer
    assert "north-district" in response.answer
    assert "Synthetic district notified cases" in (
        " ".join(item.title for item in response.evidence)
    )
    generic_answer = response.answer.casefold()
    for forbidden in ("azilal", "morocco", "enpsf", "srec"):
        assert forbidden not in generic_answer
