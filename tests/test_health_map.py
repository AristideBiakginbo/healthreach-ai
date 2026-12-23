"""Tests for the unified Health Intelligence Map service, UI, and data rules."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import geopandas as gpd
import pytest
from fastapi.testclient import TestClient
from shapely.geometry import Point, Polygon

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
from app.main import app
from app.optimization.schemas import MCLPSolution, SelectedOptimizationSite
from app.optimization.solution_storage import store_mclp_solution
from app.optimization.solver import solution_identity
from app.ui import health_map as health_map_ui
from app.ui import health_map_service as hms
from app.ui.copy import WORKSPACE_NAVIGATION_GROUPS


def _make_study_area(
    study_area_id: str,
    *,
    region: str = "Test Region",
    country_name: str = "Test Country",
    iso_code: str = "GB",
    crs: str = "EPSG:32630",
    thresholds: tuple[int, ...] = (15, 30, 60),
    availability: DataAvailability = DataAvailability.VALIDATED,
) -> StudyArea:
    return StudyArea(
        study_area_id=study_area_id,
        country_name=country_name,
        iso_country_code=iso_code,
        administrative_region=region,
        projected_crs=crs,
        travel_mode="driving",
        accessibility_thresholds_minutes=thresholds,
        population_reference_year=2025,
        data_availability=availability,
    )


def _make_catalog(
    study_area_id: str,
    classification: DataClassification,
    road_checksum: str | None = None,
) -> list[DatasetCatalogRecord]:
    records = [
        DatasetCatalogRecord(
            dataset_id=f"{study_area_id}-administrative",
            study_area_id=study_area_id,
            dataset_name="Boundary",
            source_organization="Test",
            classification=classification,
            availability_status=DatasetStatus.VALIDATED,
            validation_status=ValidationStatus.VALIDATED,
        ),
        DatasetCatalogRecord(
            dataset_id=f"{study_area_id}-facilities",
            study_area_id=study_area_id,
            dataset_name="Facilities",
            source_organization="Test",
            classification=classification,
            availability_status=DatasetStatus.VALIDATED,
            validation_status=ValidationStatus.VALIDATED,
        ),
    ]
    if road_checksum is not None:
        records.append(
            DatasetCatalogRecord(
                dataset_id=f"{study_area_id}-roads",
                study_area_id=study_area_id,
                dataset_name="Roads",
                source_organization="Test",
                source_url="https://example.test/roads",
                data_format="GRAPHML",
                crs="EPSG:4326",
                file_checksum=f"sha256:{road_checksum}",
                classification=classification,
                availability_status=DatasetStatus.VALIDATED,
                validation_status=ValidationStatus.VALIDATED,
            )
        )
    return records


def _write_study_area_fixture(
    base_dir: Path,
    area: StudyArea,
    *,
    analysis_id: str = "a" * 24,
    include_cells: bool = True,
    include_boundary: bool = True,
    include_facilities: bool = True,
    include_pop_geojson: bool = False,
    facility_name: str = "Central Hospital",
    override_checksums: dict[str, str] | None = None,
    override_fingerprint: str | None = None,
) -> dict[str, str]:
    base_dir.mkdir(parents=True, exist_ok=True)
    if include_boundary:
        boundary = gpd.GeoDataFrame(
            {"name": ["Test Polygon"]},
            geometry=[Polygon([(-1.0, 51.0), (-0.5, 51.0), (-0.5, 51.5), (-1.0, 51.5)])],
            crs="EPSG:4326",
        )
        boundary.to_file(base_dir / "administrative.geojson", driver="GeoJSON")

    if include_facilities:
        facilities = gpd.GeoDataFrame(
            {
                "name": [facility_name, "North Clinic"],
                "facility_type": ["hospital", "clinic"],
            },
            geometry=[Point(-0.8, 51.2), Point(-0.6, 51.4)],
            crs="EPSG:4326",
        )
        facilities.to_file(base_dir / "facilities.geojson", driver="GeoJSON")

    if include_pop_geojson:
        pop_gdf = gpd.GeoDataFrame(
            {
                "cell_id": ["p1", "p2"],
                "population": [120.0, 380.0],
                "reference_year": [2025, 2025],
            },
            geometry=[Point(-0.9, 51.1), Point(-0.7, 51.3)],
            crs="EPSG:4326",
        )
        pop_gdf.to_file(base_dir / "population.geojson", driver="GeoJSON")

    (base_dir / "roads.graphml").write_bytes(b"fixture-graph-not-parsed")
    checksums = source_checksums(base_dir)
    config = resolve_accessibility_configuration(area)

    if include_cells:
        cells = gpd.GeoDataFrame(
            {
                "cell_id": ["c1", "c2", "c3", "c4"],
                "study_area_id": [area.study_area_id] * 4,
                "analysis_id": [analysis_id] * 4,
                "population": [100.0, 200.0, 50.0, 50.0],
                "reference_year": [2025] * 4,
                "longitude": [-0.9, -0.8, -0.7, -0.6],
                "latitude": [51.1, 51.2, 51.3, 51.4],
                "road_node": ["n1", "n2", "n3", None],
                "snapping_distance_m": [10.0, 20.0, 30.0, None],
                "snapping_status": ["snapped", "snapped", "snapped", "beyond_maximum"],
                "nearest_facility_id": ["f1", "f1", None, None],
                "network_travel_time_s": [500.0, 2400.0, None, None],
                "connector_travel_time_s": [10.0, 20.0, 30.0, None],
                "total_travel_time_s": [510.0, 2420.0, None, None],
                "reachability_status": ["reachable", "reachable", "unreachable", "unsnapped"],
            },
            geometry=[
                Polygon([(-0.95, 51.05), (-0.85, 51.05), (-0.85, 51.15), (-0.95, 51.15)]),
                Polygon([(-0.85, 51.15), (-0.75, 51.15), (-0.75, 51.25), (-0.85, 51.25)]),
                Polygon([(-0.75, 51.25), (-0.65, 51.25), (-0.65, 51.35), (-0.75, 51.35)]),
                Polygon([(-0.65, 51.35), (-0.55, 51.35), (-0.55, 51.45), (-0.65, 51.45)]),
            ],
            crs="EPSG:4326",
        )
        cells.to_parquet(base_dir / "accessibility-cells.parquet")

        metadata = {
            "analysis_id": analysis_id,
            "study_area_id": area.study_area_id,
            "created_at": "2026-12-22T12:00:00+00:00",
            "algorithm_version": "healthreach-accessibility-v3",
            "dataset_checksums": (
                override_checksums if override_checksums is not None else checksums
            ),
            "parameters": {
                "threshold_minutes": list(area.accessibility_thresholds_minutes),
                "effective_facility_categories": ["clinic", "hospital"],
                "road_graph_source_crs": "EPSG:4326",
                "road_graph_crs_provenance": (
                    f"validated_catalog:{area.study_area_id}-roads:sha256:{checksums['roads.graphml']}"
                ),
                "configuration_fingerprint": override_fingerprint or config.fingerprint,
            },
        }
        (base_dir / "accessibility-analysis.json").write_text(
            json.dumps(metadata),
            encoding="utf-8",
        )
    return checksums


def _write_solution(
    area_id: str,
    baseline_id: str,
    checksums: dict[str, str],
    *,
    p: int = 1,
    threshold_seconds: float = 1800.0,
) -> MCLPSolution:
    candidate_set_id = "b" * 24
    routing_id = "c" * 24
    input_checksums = {
        "baseline_cells_sha256": hashlib.sha256(b"cells").hexdigest(),
        "candidate_set_sha256": hashlib.sha256(b"cands").hexdigest(),
        "routing_relation_sha256": hashlib.sha256(b"routes").hexdigest(),
    }
    scipy_version = "1.18.1"
    sol_id = solution_identity(
        baseline_id,
        candidate_set_id,
        routing_id,
        p,
        threshold_seconds,
        input_checksums,
        scipy_version,
    )
    solution = MCLPSolution(
        solution_id=sol_id,
        baseline_id=baseline_id,
        candidate_set_id=candidate_set_id,
        routing_relation_id=routing_id,
        p=p,
        selected_site_count=1,
        selected_candidate_ids=("d" * 24,),
        selected_sites=(
            SelectedOptimizationSite(candidate_id="d" * 24, longitude=-0.72, latitude=51.28),
        ),
        threshold_seconds=threshold_seconds,
        solver_status="optimal",
        solver_status_code=0,
        solver_status_message="Optimal",
        objective_value=50.0,
        baseline_modeled_population=400.0,
        baseline_covered_population=100.0,
        newly_covered_population=50.0,
        total_covered_population_after_optimization=150.0,
        baseline_coverage_percent_of_modeled_population=25.0,
        newly_covered_percent_of_modeled_population=12.5,
        total_coverage_percent_of_modeled_population=37.5,
        coverage_gain_percentage_points=12.5,
        coverage_gain_percent_of_baseline_covered_population=50.0,
        solver_name="scipy.optimize.milp",
        solver_backend="HiGHS",
        scipy_version=scipy_version,
        python_version="3.12.6",
        algorithm_version="binary-mclp-v1",
        input_checksums=input_checksums,
        source_dataset_checksums=checksums,
        candidate_sites_are_hypothetical=True,
        feasibility_note=(
            "Candidate points are hypothetical road-associated locations; "
            "feasibility is unverified."
        ),
    )
    store_mclp_solution(area_id, solution)
    return solution


def _install_fixture_env(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    areas: list[StudyArea],
    records: list[DatasetCatalogRecord],
    declarations: dict[str, AuthoritativeGraphCRSDeclaration],
) -> None:
    monkeypatch.setattr(
        "app.data_engineering.storage.DATA_ROOT",
        tmp_path,
    )
    monkeypatch.setattr(
        hms,
        "study_area_directory",
        lambda area_id: tmp_path / "processed" / area_id,
    )
    monkeypatch.setattr(
        "app.optimization.solution_storage.study_area_directory",
        lambda area_id: tmp_path / "processed" / area_id,
    )
    monkeypatch.setattr(hms, "list_study_areas", lambda: areas)
    monkeypatch.setattr(health_map_ui, "list_study_areas", lambda: areas)
    monkeypatch.setattr(
        hms,
        "list_catalog",
        lambda area_id=None: [
            r for r in records if area_id is None or r.study_area_id == area_id
        ],
    )
    monkeypatch.setattr(
        health_map_ui,
        "list_catalog",
        lambda area_id=None: [
            r for r in records if area_id is None or r.study_area_id == area_id
        ],
    )
    def _lookup_declaration(
        area_id: str,
        checksum: str,
    ) -> AuthoritativeGraphCRSDeclaration | None:
        declaration = declarations.get(area_id)
        if declaration is not None and declaration.verified_checksum == f"sha256:{checksum}":
            return declaration
        return None

    monkeypatch.setattr(
        hms,
        "authoritative_road_graph_crs",
        _lookup_declaration,
    )
    monkeypatch.setattr(
        health_map_ui,
        "get_settings",
        lambda: SimpleNamespace(preferred_real_pilot_study_area_id=areas[0].study_area_id),
    )


def _declaration_for(area_id: str, road_checksum: str) -> AuthoritativeGraphCRSDeclaration:
    return AuthoritativeGraphCRSDeclaration(
        crs="EPSG:4326",
        study_area_id=area_id,
        dataset_id=f"{area_id}-roads",
        source_organization="Test",
        source_url="https://example.test/roads",
        data_format="graphml",
        availability_status="validated",
        validation_status="validated",
        file_checksum=f"sha256:{road_checksum}",
        verified_checksum=f"sha256:{road_checksum}",
    )


def test_navigation_keeps_only_overview_active_and_includes_health_map() -> None:
    active_items = [
        label
        for _, items in WORKSPACE_NAVIGATION_GROUPS
        for label, _, is_active in items
        if is_active
    ]
    all_labels = [
        label for _, items in WORKSPACE_NAVIGATION_GROUPS for label, _, _ in items
    ]
    assert active_items == ["Overview"]
    assert "Health Map" in all_labels


def test_all_layers_available_and_kpi_matches_equity_formula(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    area = _make_study_area("real-area")
    area_dir = tmp_path / "processed" / area.study_area_id
    analysis_id = "a" * 24
    checksums = _write_study_area_fixture(
        area_dir,
        area,
        analysis_id=analysis_id,
        facility_name="<script>alert(1)</script> General",
    )
    records = _make_catalog(area.study_area_id, DataClassification.REAL, checksums["roads.graphml"])
    _install_fixture_env(
        monkeypatch,
        tmp_path,
        [area],
        records,
        {area.study_area_id: _declaration_for(area.study_area_id, checksums["roads.graphml"])},
    )
    current_sol = _write_solution(area.study_area_id, analysis_id, checksums, p=1)

    bundle = hms.load_health_map_bundle(area.study_area_id, selected_threshold_minutes=30)

    assert bundle.classification_kind == "real"
    assert bundle.selected_threshold_minutes == 30
    assert bundle.modeled_population_total == pytest.approx(400.0)
    # 100 / 400 = 25% covered at 30 min; priority = 75%
    assert bundle.priority_coverage_percent == pytest.approx(25.0)
    assert bundle.priority_score_percent == pytest.approx(75.0)
    assert bundle.facility_type_counts == {"hospital": 1, "clinic": 1}
    assert bundle.selected_solution_id == current_sol.solution_id

    for layer_id in hms.LAYER_IDS:
        assert bundle.layers[layer_id].status == hms.LayerStatus.AVAILABLE
        assert bundle.layers[layer_id].can_display is True
    assert bundle.layers["optimization"].is_historical is False
    assert bundle.layers["optimization"].is_hypothetical is True

    # Ensure facility tooltip HTML-escapes untrusted names.
    fac_features = bundle.geojson["facilities"]["features"]
    assert isinstance(fac_features, list)
    first_tooltip = str(fac_features[0]["properties"]["tooltip"])
    assert "<script>" not in first_tooltip
    assert "&lt;script&gt;" in first_tooltip


def test_stale_accessibility_and_incompatible_optimization_handling(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    area = _make_study_area("stale-area")
    area_dir = tmp_path / "processed" / area.study_area_id
    analysis_id = "a" * 24
    checksums = _write_study_area_fixture(
        area_dir,
        area,
        analysis_id=analysis_id,
        override_checksums={"roads.graphml": "0" * 64},
    )
    stale_checksums = dict(checksums)
    stale_checksums["roads.graphml"] = "0" * 64
    records = _make_catalog(area.study_area_id, DataClassification.REAL, checksums["roads.graphml"])
    _install_fixture_env(
        monkeypatch,
        tmp_path,
        [area],
        records,
        {area.study_area_id: _declaration_for(area.study_area_id, checksums["roads.graphml"])},
    )
    _write_solution(area.study_area_id, analysis_id, stale_checksums)

    bundle = hms.load_health_map_bundle(area.study_area_id)

    assert bundle.layers["boundary"].status == hms.LayerStatus.AVAILABLE
    assert bundle.layers["facilities"].status == hms.LayerStatus.AVAILABLE
    assert bundle.layers["accessibility"].status == hms.LayerStatus.STALE
    assert bundle.layers["priority"].status == hms.LayerStatus.STALE
    assert bundle.layers["population"].status == hms.LayerStatus.STALE
    assert bundle.layers["optimization"].status == hms.LayerStatus.INCOMPATIBLE
    assert "accessibility" not in bundle.geojson
    assert "priority" not in bundle.geojson
    assert "optimization" not in bundle.geojson
    assert bundle.incompatible_solution_count == 1


def test_historical_solution_flagged_distinct_from_current_baseline(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    area = _make_study_area("hist-area")
    area_dir = tmp_path / "processed" / area.study_area_id
    checksums = _write_study_area_fixture(area_dir, area, analysis_id="a" * 24)
    records = _make_catalog(area.study_area_id, DataClassification.REAL, checksums["roads.graphml"])
    _install_fixture_env(
        monkeypatch,
        tmp_path,
        [area],
        records,
        {area.study_area_id: _declaration_for(area.study_area_id, checksums["roads.graphml"])},
    )
    hist_sol = _write_solution(area.study_area_id, "f" * 24, checksums)

    bundle = hms.load_health_map_bundle(area.study_area_id)

    opt_meta = bundle.layers["optimization"]
    assert opt_meta.status == hms.LayerStatus.AVAILABLE
    assert opt_meta.is_historical is True
    assert opt_meta.is_hypothetical is True
    assert "historical" in opt_meta.label.casefold()
    assert bundle.selected_solution_id == hist_sol.solution_id
    assert any(s.is_historical and s.compatible for s in bundle.optimization_solutions)


def test_synthetic_area_uses_geojson_fallback_and_marks_synthetic(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    area = _make_study_area("synth-area", country_name="Fictional", iso_code="JP", crs="EPSG:32654")
    area_dir = tmp_path / "processed" / area.study_area_id
    checksums = _write_study_area_fixture(
        area_dir,
        area,
        include_cells=False,
        include_pop_geojson=True,
    )
    records = _make_catalog(
        area.study_area_id,
        DataClassification.SYNTHETIC,
        checksums["roads.graphml"],
    )
    _install_fixture_env(
        monkeypatch,
        tmp_path,
        [area],
        records,
        {area.study_area_id: _declaration_for(area.study_area_id, checksums["roads.graphml"])},
    )

    bundle = hms.load_health_map_bundle(area.study_area_id)

    assert bundle.classification_kind == "synthetic"
    assert bundle.layers["population"].status == hms.LayerStatus.AVAILABLE
    assert "Synthetic" in bundle.layers["population"].label
    assert "Synthetic" in bundle.layers["facilities"].label
    assert bundle.layers["accessibility"].status == hms.LayerStatus.UNAVAILABLE
    assert bundle.modeled_population_total == pytest.approx(500.0)
    assert any("SYNTHETIC DEMONSTRATION DATA" in item for item in bundle.limitations)


def test_mixed_classification_is_explicitly_flagged(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    area = _make_study_area("mixed-area")
    area_dir = tmp_path / "processed" / area.study_area_id
    checksums = _write_study_area_fixture(area_dir, area, include_cells=False)
    records = _make_catalog(
        area.study_area_id,
        DataClassification.REAL,
        checksums["roads.graphml"],
    )
    records.append(
        DatasetCatalogRecord(
            dataset_id="mixed-area-extra",
            study_area_id="mixed-area",
            dataset_name="Extra synthetic",
            source_organization="Test",
            classification=DataClassification.SYNTHETIC,
            availability_status=DatasetStatus.VALIDATED,
            validation_status=ValidationStatus.VALIDATED,
        )
    )
    _install_fixture_env(
        monkeypatch,
        tmp_path,
        [area],
        records,
        {area.study_area_id: _declaration_for(area.study_area_id, checksums["roads.graphml"])},
    )

    bundle = hms.load_health_map_bundle(area.study_area_id)

    assert bundle.classification_kind == "mixed"
    assert any("MIXED CLASSIFICATION" in item for item in bundle.limitations)


def test_missing_datasets_keep_layers_unavailable_without_fabricating(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    area = _make_study_area("empty-area", availability=DataAvailability.NOT_ASSESSED)
    (tmp_path / "processed" / area.study_area_id).mkdir(parents=True)
    _install_fixture_env(monkeypatch, tmp_path, [area], [], {})

    bundle = hms.load_health_map_bundle(area.study_area_id)

    assert bundle.has_map_geometry is False
    assert bundle.center is None
    assert bundle.modeled_population_total is None
    for layer_id in hms.LAYER_IDS:
        assert bundle.layers[layer_id].status == hms.LayerStatus.UNAVAILABLE


def test_map_js_payload_and_toggle_script_escape_and_include_visible_only(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    area = _make_study_area("js-area")
    area_dir = tmp_path / "processed" / area.study_area_id
    checksums = _write_study_area_fixture(area_dir, area)
    records = _make_catalog(area.study_area_id, DataClassification.REAL, checksums["roads.graphml"])
    _install_fixture_env(
        monkeypatch,
        tmp_path,
        [area],
        records,
        {area.study_area_id: _declaration_for(area.study_area_id, checksums["roads.graphml"])},
    )

    bundle = hms.load_health_map_bundle(area.study_area_id)
    payload = json.loads(hms.map_layer_js_payload(bundle))
    assert set(payload.keys()) == {
        "boundary",
        "population",
        "facilities",
        "accessibility",
        "priority",
    }
    assert payload["boundary"]["visible"] is True
    assert payload["facilities"]["visible"] is True
    assert payload["accessibility"]["visible"] is True
    assert payload["population"]["visible"] is False
    assert payload["priority"]["visible"] is False

    toggle_on = health_map_ui.build_layer_toggle_js(42, "population", True)
    toggle_off = health_map_ui.build_layer_toggle_js(42, "boundary", False)
    assert "addTo(state.map)" in toggle_on
    assert "removeLayer(lyr)" in toggle_off
    init_js = health_map_ui.build_leaflet_init_js(42, bundle)
    assert "hrBoundaryPane" in init_js
    assert "hrOptimizationPane" in init_js
    assert "fitBounds" in init_js


def test_map_page_switches_study_areas_and_renders_warnings(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    real_area = _make_study_area("real-map", region="Real Pilot")
    synth_area = _make_study_area(
        "synth-map",
        region="Synthetic Demo",
        country_name="Fictional",
        iso_code="JP",
        crs="EPSG:32654",
    )
    real_dir = tmp_path / "processed" / real_area.study_area_id
    synth_dir = tmp_path / "processed" / synth_area.study_area_id
    real_checksums = _write_study_area_fixture(real_dir, real_area, analysis_id="a" * 24)
    synth_checksums = _write_study_area_fixture(
        synth_dir,
        synth_area,
        include_cells=False,
        include_pop_geojson=True,
    )
    records = _make_catalog(
        real_area.study_area_id,
        DataClassification.REAL,
        real_checksums["roads.graphml"],
    ) + _make_catalog(
        synth_area.study_area_id,
        DataClassification.SYNTHETIC,
        synth_checksums["roads.graphml"],
    )
    _install_fixture_env(
        monkeypatch,
        tmp_path,
        [real_area, synth_area],
        records,
        {
            real_area.study_area_id: _declaration_for(
                real_area.study_area_id,
                real_checksums["roads.graphml"],
            ),
            synth_area.study_area_id: _declaration_for(
                synth_area.study_area_id,
                synth_checksums["roads.graphml"],
            ),
        },
    )
    _write_solution(real_area.study_area_id, "e" * 24, real_checksums)

    with TestClient(app) as client:
        real_page = client.get("/map?study_area_id=real-map&threshold=60")
        synth_page = client.get("/map?study_area_id=synth-map")
        missing_page = client.get("/map?study_area_id=does-not-exist")

    assert real_page.status_code == 200
    assert "Health Intelligence Map" in real_page.text
    assert "Historical" in real_page.text
    assert "Map layers" in real_page.text
    assert "Legend" in real_page.text
    assert "Provenance and analysis status" in real_page.text
    assert "Data rules and limitations" in real_page.text
    assert "60 min" in real_page.text

    assert synth_page.status_code == 200
    assert "Synthetic demonstration data" in synth_page.text
    assert "Synthetic modeled population" in synth_page.text

    assert missing_page.status_code == 200
    assert "was not found" in missing_page.text
