"""Candidate generation, directed routing, and artifact-integrity tests."""

import hashlib
import json
from pathlib import Path

import geopandas as gpd
import networkx as nx
import pandas as pd
import pytest
from shapely.geometry import Polygon, box

from app.data_engineering.schemas import (
    DataClassification,
    DatasetCatalogRecord,
    DatasetStatus,
)
from app.domain.study_area import StudyArea
from app.optimization import baseline as baseline_module
from app.optimization.baseline import BaselineSnapshot, capture_baseline
from app.optimization.candidates import CandidateGenerationResult, generate_candidates
from app.optimization.routing import (
    CandidateRoutingResult,
    classify_pair_status,
    route_candidates,
)
from app.optimization.schemas import (
    BaselineContract,
    CandidateEligibility,
    CandidateGenerationParameters,
    CandidatePairStatus,
    CandidateRecord,
    CandidateRoutingDemand,
    CandidateRoutingStatus,
)
from app.optimization.storage import (
    load_candidate_set,
    load_routing_result,
    store_candidate_set,
    store_routing_result,
)

ANALYSIS_ID = "baseline-selected-01"
STUDY_AREA_ID = "test-area"


def _baseline_frame(
    analysis_id: str = ANALYSIS_ID,
    include_uncovered: bool = True,
) -> gpd.GeoDataFrame:
    rows = [
        {
            "cell_id": "a",
            "population": 10.0,
            "reachability_status": "reachable",
            "snapping_status": "snapped",
            "road_node": "A",
            "snapping_distance_m": 2.0,
            "total_travel_time_s": 2000.0,
        },
        {
            "cell_id": "b",
            "population": 10.0,
            "reachability_status": "unreachable",
            "snapping_status": "snapped",
            "road_node": "B",
            "snapping_distance_m": 4.0,
            "total_travel_time_s": None,
        },
        {
            "cell_id": "covered",
            "population": 8.0,
            "reachability_status": "reachable",
            "snapping_status": "snapped",
            "road_node": "A",
            "snapping_distance_m": 1.0,
            "total_travel_time_s": 100.0,
        },
        {
            "cell_id": "unsnapped",
            "population": 4.0,
            "reachability_status": "unsnapped",
            "snapping_status": "beyond_maximum",
            "road_node": None,
            "snapping_distance_m": 6000.0,
            "total_travel_time_s": None,
        },
        {
            "cell_id": "zero",
            "population": 0.0,
            "reachability_status": "reachable",
            "snapping_status": "snapped",
            "road_node": "A",
            "snapping_distance_m": 0.0,
            "total_travel_time_s": 0.0,
        },
    ]
    if not include_uncovered:
        rows = [rows[2], rows[3], rows[4]]
    for row in rows:
        row["study_area_id"] = STUDY_AREA_ID
        row["analysis_id"] = analysis_id
    locations = {
        "a": (-6.5, 32.1),
        "b": (-6.49, 32.1),
        "covered": (-6.5001, 32.1),
        "unsnapped": (-6.48, 32.1),
        "zero": (-6.5002, 32.1),
    }
    for row in rows:
        row["longitude"], row["latitude"] = locations[row["cell_id"]]
    return gpd.GeoDataFrame(
        rows,
        geometry=[
            box(
                locations[row["cell_id"]][0] - 0.00001,
                locations[row["cell_id"]][1] - 0.00001,
                locations[row["cell_id"]][0] + 0.00001,
                locations[row["cell_id"]][1] + 0.00001,
            )
            for row in rows
        ],
        crs="EPSG:4326",
    )


def _baseline_snapshot(
    tmp_path: Path,
    frame: gpd.GeoDataFrame | None = None,
) -> BaselineSnapshot:
    cells = frame if frame is not None else _baseline_frame()
    contract = BaselineContract(
        contract_version="1",
        study_area_id=STUDY_AREA_ID,
        baseline_analysis_id=ANALYSIS_ID,
        baseline_label="Modeled mapped-facility baseline (hospital)",
        data_classification="real",
        facility_types=("hospital",),
        selected_mapped_facility_count=10,
        dataset_checksums={
            "facilities.geojson": "a" * 64,
            "population.tif": "b" * 64,
            "roads.graphml": "c" * 64,
        },
        analysis_parameters={
            "facility_types": ["hospital"],
            "connector_speed_mps": 1.4,
            "maximum_population_snap_m": 5000.0,
        },
        source_road_crs="EPSG:4326",
        metric_crs="EPSG:32629",
        baseline_cells_sha256="d" * 64,
        source_created_at="2025-01-01T00:00:00+00:00",
        captured_at="2025-01-02T00:00:00+00:00",
    )
    return BaselineSnapshot(contract, tmp_path, cells)


def _road_graph(
    positions: dict[str, tuple[float, float]],
) -> nx.MultiDiGraph:
    graph = nx.MultiDiGraph()
    graph.graph["crs"] = "EPSG:4326"
    for node_id, (longitude, latitude) in positions.items():
        graph.add_node(node_id, x=longitude, y=latitude)
    return graph


def _parameters(
    target_count: int = 1,
    minimum_spacing_m: float | None = None,
    maximum_snap_distance_m: float = 2000.0,
) -> CandidateGenerationParameters:
    return CandidateGenerationParameters(
        threshold_minutes=15,
        target_candidate_count=target_count,
        minimum_spacing_m=minimum_spacing_m,
        maximum_snap_distance_m=maximum_snap_distance_m,
        metric_crs="EPSG:32629",
    )


def _persist_routing_fixture(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    target_count: int,
    edge: tuple[str, str, float],
    route_anchor: str | None = None,
) -> tuple[
    BaselineSnapshot,
    CandidateGenerationResult,
    CandidateRoutingResult,
    Path,
]:
    baseline = _baseline_snapshot(tmp_path)
    graph = _road_graph({"A": (-6.5, 32.1), "B": (-6.49, 32.1)})
    graph.add_edge(edge[0], edge[1], travel_time_s=edge[2])
    candidate_set = generate_candidates(
        baseline,
        graph,
        _parameters(target_count=target_count),
    )
    monkeypatch.setattr(
        "app.optimization.storage.study_area_directory",
        lambda _: tmp_path / STUDY_AREA_ID,
    )
    store_candidate_set(baseline, candidate_set)
    candidate_ids = (
        None
        if route_anchor is None
        else (
            next(
                item.candidate_id
                for item in candidate_set.candidates
                if item.anchor_cell_id == route_anchor
            ),
        )
    )
    routed = route_candidates(
        graph,
        candidate_set.candidates,
        candidate_set.routing_demands,
        connector_speed_mps=1.4,
        candidate_ids=candidate_ids,
    )
    routing_path = store_routing_result(baseline.contract, candidate_set, routed)
    return baseline, candidate_set, routed, routing_path


def _refresh_routing_manifest_checksum(
    routing_path: Path,
    filename: str,
) -> None:
    manifest_path = routing_path / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["file_checksums"][filename] = hashlib.sha256(
        (routing_path / filename).read_bytes()
    ).hexdigest()
    manifest_path.write_text(
        json.dumps(manifest, indent=2, sort_keys=True),
        encoding="utf-8",
    )


def _update_routing_manifest(routing_path: Path, updates: dict[str, object]) -> None:
    manifest_path = routing_path / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest.update(updates)
    manifest_path.write_text(
        json.dumps(manifest, indent=2, sort_keys=True),
        encoding="utf-8",
    )


def test_baseline_selection_captures_identity_and_survives_later_analysis(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source_directory = tmp_path / STUDY_AREA_ID
    source_directory.mkdir()
    for filename in (
        "facilities.geojson",
        "population.geojson",
        "roads.graphml",
    ):
        (source_directory / filename).write_text(filename, encoding="utf-8")
    frame = _baseline_frame()
    frame.to_parquet(source_directory / "accessibility-cells.parquet", index=False)
    checksums = baseline_module.source_checksums(source_directory)
    (source_directory / "accessibility-analysis.json").write_text(
        json.dumps(
            {
                "analysis_id": ANALYSIS_ID,
                "study_area_id": STUDY_AREA_ID,
                "created_at": "2025-01-01T00:00:00+00:00",
                "data_classification": "real",
                "selected_mapped_facility_count": 10,
                "dataset_checksums": checksums,
                "parameters": {
                    "facility_types": ["hospital"],
                    "maximum_population_snap_m": 5000.0,
                    "connector_speed_mps": 1.4,
                },
            }
        ),
        encoding="utf-8",
    )
    area = StudyArea(
        study_area_id=STUDY_AREA_ID,
        country_name="Test Country",
        iso_country_code="GB",
        projected_crs="EPSG:32629",
    )
    road_record = DatasetCatalogRecord(
        dataset_id=f"{STUDY_AREA_ID}-roads",
        study_area_id=STUDY_AREA_ID,
        dataset_name="Test road graph",
        source_organization="Test source",
        crs="EPSG:4326",
        classification=DataClassification.REAL,
        availability_status=DatasetStatus.VALIDATED,
    )
    monkeypatch.setattr(
        baseline_module,
        "study_area_directory",
        lambda _: source_directory,
    )
    monkeypatch.setattr(baseline_module, "get_study_area", lambda _: area)
    monkeypatch.setattr(baseline_module, "list_catalog", lambda _: [road_record])

    snapshot = capture_baseline(STUDY_AREA_ID, ANALYSIS_ID)
    assert snapshot.contract.baseline_analysis_id == ANALYSIS_ID
    assert snapshot.contract.facility_types == ("hospital",)
    assert snapshot.contract.selected_mapped_facility_count == 10
    assert snapshot.contract.baseline_label.startswith("Modeled mapped-facility baseline")
    assert snapshot.contract.dataset_checksums == checksums

    later_frame = frame.copy()
    later_frame["analysis_id"] = "later-analysis"
    later_frame.to_parquet(source_directory / "accessibility-cells.parquet", index=False)
    (source_directory / "accessibility-analysis.json").write_text(
        json.dumps({"analysis_id": "later-analysis"}),
        encoding="utf-8",
    )
    reloaded = capture_baseline(STUDY_AREA_ID, ANALYSIS_ID)
    assert reloaded.cells["analysis_id"].unique().tolist() == [ANALYSIS_ID]
    assert reloaded.contract.baseline_cells_sha256 == snapshot.contract.baseline_cells_sha256


def test_baseline_rejects_invalid_geometry(
    tmp_path: Path,
) -> None:
    frame = _baseline_frame()
    frame.loc[0, "geometry"] = Polygon(
        [(-6.5, 32.1), (-6.4, 32.2), (-6.5, 32.2), (-6.4, 32.1), (-6.5, 32.1)]
    )
    snapshot = _baseline_snapshot(tmp_path, frame)
    from app.optimization.baseline import _validate_cells

    with pytest.raises(ValueError, match="invalid geometry"):
        _validate_cells(snapshot.cells, STUDY_AREA_ID, ANALYSIS_ID)


def test_candidate_generation_is_deterministic_and_excludes_covered_unsnapped_and_zero(
    tmp_path: Path,
) -> None:
    baseline = _baseline_snapshot(tmp_path)
    graph = _road_graph(
        {"A": (-6.5, 32.1), "B": (-6.49, 32.1), "C": (-6.45, 32.1)}
    )

    first = generate_candidates(baseline, graph, _parameters())
    second = generate_candidates(baseline, graph, _parameters())

    assert first.candidate_set_id == second.candidate_set_id
    assert first.candidates == second.candidates
    assert first.candidates[0].anchor_cell_id == "a"
    assert first.candidates[0].graph_node_id == "A"
    assert first.candidates[0].snapping_status == "snapped"
    assert first.candidates[0].candidate_set_id == first.candidate_set_id
    assert first.candidates[0].threshold_minutes == 15
    assert first.candidates[0].requested_candidate_count == 1
    assert first.candidate_geometries[0].x == first.candidates[0].longitude
    assert first.candidates[0].supporting_demand_cell_count == 2
    assert first.candidates[0].support_population == 20
    assert first.summary["eligible_demand_cell_count"] == 2
    assert first.summary["already_demonstrated_cell_count"] == 1
    assert first.summary["unsnapped_cell_count"] == 1
    assert first.summary["observed_zero_population_cell_count"] == 1
    assert first.summary["unsnapped_exclusions_by_status"] == {
        "beyond_maximum": {"cell_count": 1, "population": 4.0}
    }
    assert {item.demand_cell_id for item in first.routing_demands} == {"a", "b"}
    assert sum(item.population for item in first.support) == first.summary[
        "eligible_demand_population"
    ]


def test_candidate_anchor_is_population_weighted_medoid(tmp_path: Path) -> None:
    locations = [
        ("a", -6.50, 11.125),
        ("b", -6.49, 23.375),
        ("c", -6.48, 6.75),
        ("heavy", -6.47, 100.625),
    ]
    rows = [
        {
            "cell_id": cell_id,
            "study_area_id": STUDY_AREA_ID,
            "analysis_id": ANALYSIS_ID,
            "population": population,
            "longitude": longitude,
            "latitude": 32.1,
            "reachability_status": "unreachable",
            "snapping_status": "snapped",
            "road_node": cell_id,
            "snapping_distance_m": 0.0,
            "total_travel_time_s": None,
        }
        for cell_id, longitude, population in locations
    ]
    frame = gpd.GeoDataFrame(
        rows,
        geometry=[
            box(longitude - 0.00001, 32.1 - 0.00001, longitude + 0.00001, 32.1 + 0.00001)
            for _, longitude, _ in locations
        ],
        crs="EPSG:4326",
    )
    graph = _road_graph(
        {cell_id: (longitude, 32.1) for cell_id, longitude, _ in locations}
    )

    result = generate_candidates(_baseline_snapshot(tmp_path, frame), graph, _parameters())

    assert result.candidates[0].anchor_cell_id == "heavy"
    assert result.candidates[0].support_population == pytest.approx(141.875)
    assert sum(item.population for item in result.support) == pytest.approx(141.875)


def test_fractional_population_precision_survives_candidate_artifact_reload(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    frame = _baseline_frame()
    frame.loc[frame["cell_id"] == "a", "population"] = 87.625
    frame.loc[frame["cell_id"] == "b", "population"] = 125.3125
    baseline = _baseline_snapshot(tmp_path, frame)
    graph = _road_graph({"A": (-6.5, 32.1), "B": (-6.49, 32.1)})
    result = generate_candidates(baseline, graph, _parameters())
    monkeypatch.setattr(
        "app.optimization.storage.study_area_directory",
        lambda _: tmp_path / STUDY_AREA_ID,
    )

    artifact_path = store_candidate_set(baseline, result)
    reloaded = load_candidate_set(
        STUDY_AREA_ID,
        result.candidate_set_id,
        baseline.contract,
    )
    manifest = json.loads(
        (artifact_path / "manifest.json").read_text(encoding="utf-8")
    )

    assert result.candidates[0].anchor_cell_id == "b"
    assert result.candidates[0].support_population == pytest.approx(212.9375)
    assert sum(item.population for item in result.support) == pytest.approx(212.9375)
    assert reloaded.candidates[0].support_population == pytest.approx(212.9375)
    assert {
        item.demand_cell_id: item.population for item in reloaded.support
    } == pytest.approx({"a": 87.625, "b": 125.3125})
    assert reloaded.summary["eligible_demand_population"] == pytest.approx(212.9375)
    assert set(manifest["file_checksums"]) == {
        "candidates.parquet",
        "support.parquet",
        "routing-demands.parquet",
    }


def test_candidate_generation_rejects_geographic_metric_crs(tmp_path: Path) -> None:
    baseline = _baseline_snapshot(tmp_path)
    graph = _road_graph({"A": (-6.5, 32.1)})
    parameters = CandidateGenerationParameters(
        threshold_minutes=15,
        target_candidate_count=1,
        maximum_snap_distance_m=5000,
        metric_crs="EPSG:4326",
    )

    with pytest.raises(ValueError, match="projected metric CRS"):
        generate_candidates(baseline, graph, parameters)


def test_candidates_report_duplicate_nodes_and_minimum_spacing(tmp_path: Path) -> None:
    baseline = _baseline_snapshot(tmp_path)
    one_node_graph = _road_graph({"road": (-6.495, 32.1)})
    duplicates = generate_candidates(
        baseline,
        one_node_graph,
        _parameters(target_count=2),
    )
    assert sum(
        candidate.eligibility_status == CandidateEligibility.ELIGIBLE
        for candidate in duplicates.candidates
    ) == 1
    assert any(
        candidate.ineligibility_reason == "duplicate_graph_node"
        for candidate in duplicates.candidates
    )

    two_node_graph = _road_graph(
        {"A": (-6.5, 32.1), "B": (-6.49, 32.1)}
    )
    spaced = generate_candidates(
        baseline,
        two_node_graph,
        _parameters(target_count=2, minimum_spacing_m=2000),
    )
    assert sum(
        candidate.eligibility_status == CandidateEligibility.ELIGIBLE
        for candidate in spaced.candidates
    ) == 1
    assert any(
        candidate.ineligibility_reason == "minimum_spacing"
        for candidate in spaced.candidates
    )


def test_candidates_outside_snap_distance_are_explicitly_ineligible(
    tmp_path: Path,
) -> None:
    baseline = _baseline_snapshot(tmp_path)
    graph = _road_graph({"far": (20.0, 20.0)})

    result = generate_candidates(
        baseline,
        graph,
        _parameters(maximum_snap_distance_m=1),
    )

    assert all(
        candidate.eligibility_status == CandidateEligibility.INELIGIBLE
        and candidate.ineligibility_reason == "anchor_not_snapped"
        for candidate in result.candidates
    )


def test_empty_or_zero_population_candidate_demand_is_insufficient(tmp_path: Path) -> None:
    baseline = _baseline_snapshot(tmp_path, _baseline_frame(include_uncovered=False))
    graph = _road_graph({"A": (-6.5, 32.1)})

    with pytest.raises(ValueError, match="No valid positive-population"):
        generate_candidates(baseline, graph, _parameters())


def test_directed_sparse_routing_preserves_connectors_and_fractional_weights() -> None:
    graph = _road_graph(
        {"A": (-6.5, 32.1), "B": (-6.49, 32.1), "C": (-6.48, 32.1)}
    )
    graph.add_edge("A", "B", key=0, travel_time_s=3.0)
    graph.add_edge("A", "B", key=1, travel_time_s=1.25)
    graph.add_edge("B", "C", key=0, travel_time_s=2.5)
    candidate_c = CandidateRecord(
        candidate_id="candidate-c",
        candidate_set_id="f" * 24,
        candidate_algorithm_version="weighted-medoid-v1",
        source_baseline_analysis_id=ANALYSIS_ID,
        anchor_cell_id="anchor-c",
        anchor_longitude=-6.48,
        anchor_latitude=32.1,
        longitude=-6.48,
        latitude=32.1,
        graph_node_id="C",
        graph_node_longitude=-6.48,
        graph_node_latitude=32.1,
        snap_distance_m=0.7,
        snapping_status="snapped",
        support_population=1,
        supporting_demand_cell_count=1,
        threshold_minutes=15,
        requested_candidate_count=1,
        maximum_snap_distance_m=2000,
        max_iterations=10,
        metric_crs="EPSG:32629",
        eligibility_status=CandidateEligibility.ELIGIBLE,
    )
    candidate_a = candidate_c.model_copy(
        update={
            "candidate_id": "candidate-a",
            "graph_node_id": "A",
            "graph_node_longitude": -6.5,
            "anchor_cell_id": "anchor-a",
            "longitude": -6.5,
        }
    )
    demand = (
        CandidateRoutingDemand(
            demand_cell_id="demand-a",
            population=1,
            graph_node_id="A",
            snapping_distance_m=0.35,
        ),
        CandidateRoutingDemand(
            demand_cell_id="demand-c",
            population=1,
            graph_node_id="C",
            snapping_distance_m=0,
        ),
    )

    result = route_candidates(
        graph,
        (candidate_a, candidate_c),
        demand,
        connector_speed_mps=1.4,
        candidate_ids=("candidate-c",),
    )

    assert len(result.relations) == 2
    relation = next(
        item for item in result.relations if item.demand_cell_id == "demand-a"
    )
    assert relation.candidate_id == "candidate-c"
    assert relation.demand_cell_id == "demand-a"
    assert relation.network_travel_time_s == pytest.approx(3.75)
    assert relation.candidate_connector_travel_time_s == pytest.approx(0.5)
    assert relation.demand_connector_travel_time_s == pytest.approx(0.25)
    assert relation.total_travel_time_s == pytest.approx(4.5)
    assert relation.reachability_status == CandidatePairStatus.REACHABLE
    assert classify_pair_status(
        "candidate-c",
        "demand-c",
        result,
        "snapped",
        CandidateEligibility.ELIGIBLE,
    ) == CandidatePairStatus.REACHABLE
    assert classify_pair_status(
        "candidate-a",
        "demand-a",
        result,
        "snapped",
        CandidateEligibility.ELIGIBLE,
    ) == CandidatePairStatus.UNCOMPUTED
    assert classify_pair_status(
        "candidate-c",
        "demand-a",
        result,
        "beyond_maximum",
        CandidateEligibility.ELIGIBLE,
    ) == CandidatePairStatus.UNSNAPPED
    assert any(
        completion.candidate_id == "candidate-a"
        and completion.status == CandidateRoutingStatus.UNCOMPUTED
        for completion in result.completions
    )


def test_complete_routing_distinguishes_unreachable_from_missing_and_uncomputed() -> None:
    graph = _road_graph({"A": (-6.5, 32.1), "B": (-6.49, 32.1)})
    graph.add_edge("A", "B", travel_time_s=1.5)
    candidate = CandidateRecord(
        candidate_id="candidate-a",
        candidate_set_id="f" * 24,
        candidate_algorithm_version="weighted-medoid-v1",
        source_baseline_analysis_id=ANALYSIS_ID,
        anchor_cell_id="anchor-a",
        anchor_longitude=-6.5,
        anchor_latitude=32.1,
        longitude=-6.5,
        latitude=32.1,
        graph_node_id="A",
        graph_node_longitude=-6.5,
        graph_node_latitude=32.1,
        snap_distance_m=0,
        snapping_status="snapped",
        support_population=1,
        supporting_demand_cell_count=1,
        threshold_minutes=15,
        requested_candidate_count=1,
        maximum_snap_distance_m=2000,
        max_iterations=10,
        metric_crs="EPSG:32629",
        eligibility_status=CandidateEligibility.ELIGIBLE,
    )
    demands = (
        CandidateRoutingDemand(
            demand_cell_id="from-a",
            population=1,
            graph_node_id="A",
            snapping_distance_m=0,
        ),
        CandidateRoutingDemand(
            demand_cell_id="from-b",
            population=1,
            graph_node_id="B",
            snapping_distance_m=0,
        ),
    )
    result = route_candidates(graph, (candidate,), demands, 1.4)

    assert classify_pair_status(
        "candidate-a",
        "from-b",
        result,
        "snapped",
        CandidateEligibility.ELIGIBLE,
    ) == CandidatePairStatus.UNREACHABLE
    assert classify_pair_status(
        "candidate-a",
        "from-a",
        result,
        "snapped",
        CandidateEligibility.ELIGIBLE,
    ) == CandidatePairStatus.REACHABLE
    with pytest.raises(ValueError, match="outside this routing relation"):
        classify_pair_status(
            "candidate-a",
            "not-computed",
            result,
            "snapped",
            CandidateEligibility.ELIGIBLE,
        )


def test_candidate_and_routing_artifacts_round_trip_with_integrity_checks(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    baseline = _baseline_snapshot(tmp_path)
    graph = _road_graph({"A": (-6.5, 32.1), "B": (-6.49, 32.1)})
    graph.add_edge("A", "B", travel_time_s=12.25)
    generated = generate_candidates(baseline, graph, _parameters())
    monkeypatch.setattr(
        "app.optimization.storage.study_area_directory",
        lambda _: tmp_path / STUDY_AREA_ID,
    )

    candidate_path = store_candidate_set(baseline, generated)
    loaded_candidates = load_candidate_set(
        STUDY_AREA_ID,
        generated.candidate_set_id,
        baseline.contract,
    )
    routed = route_candidates(
        graph,
        loaded_candidates.candidates,
        loaded_candidates.routing_demands,
        connector_speed_mps=1.4,
    )
    routing_path = store_routing_result(baseline.contract, loaded_candidates, routed)
    loaded_routing = load_routing_result(
        STUDY_AREA_ID,
        routing_path.name,
        loaded_candidates,
        baseline.contract,
    )

    assert loaded_candidates.candidates == generated.candidates
    assert loaded_candidates.support == generated.support
    assert loaded_candidates.routing_demands == generated.routing_demands
    assert loaded_routing == routed
    assert candidate_path.parent.name == "candidate-sets"
    assert routing_path.parent.name == "routing-relations"

    with (candidate_path / "support.parquet").open("ab") as artifact:
        artifact.write(b"changed")
    with pytest.raises(ValueError, match="missing or changed"):
        load_candidate_set(STUDY_AREA_ID, generated.candidate_set_id)


def test_routing_reload_requires_an_explicit_expected_baseline(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, candidate_set, _, routing_path = _persist_routing_fixture(
        tmp_path,
        monkeypatch,
        target_count=1,
        edge=("B", "A", 12.345),
    )

    with pytest.raises(ValueError, match="expected_baseline is required"):
        load_routing_result(
            STUDY_AREA_ID,
            routing_path.name,
            candidate_set,
        )


def test_routing_reload_rejects_expected_baseline_with_different_analysis_id(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    baseline, candidate_set, _, routing_path = _persist_routing_fixture(
        tmp_path,
        monkeypatch,
        target_count=1,
        edge=("B", "A", 12.345),
    )
    different_baseline = baseline.contract.model_copy(
        update={"baseline_analysis_id": "different-analysis"}
    )

    with pytest.raises(ValueError, match="Candidate set identity"):
        load_routing_result(
            STUDY_AREA_ID,
            routing_path.name,
            candidate_set,
            different_baseline,
        )


def test_routing_reload_rejects_candidate_with_mismatched_baseline_provenance(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    baseline, candidate_set, _, routing_path = _persist_routing_fixture(
        tmp_path,
        monkeypatch,
        target_count=1,
        edge=("B", "A", 12.345),
    )
    mismatched_candidates = tuple(
        candidate.model_copy(
            update={"source_baseline_analysis_id": "different-analysis"}
        )
        for candidate in candidate_set.candidates
    )
    mismatched_candidate_set = CandidateGenerationResult(
        candidate_set_id=candidate_set.candidate_set_id,
        candidates=mismatched_candidates,
        support=candidate_set.support,
        routing_demands=candidate_set.routing_demands,
        candidate_geometries=candidate_set.candidate_geometries,
        summary=candidate_set.summary,
        parameters=candidate_set.parameters,
    )

    with pytest.raises(ValueError, match="Candidate records do not match"):
        load_routing_result(
            STUDY_AREA_ID,
            routing_path.name,
            mismatched_candidate_set,
            baseline.contract,
        )


def test_routing_reload_rejects_manifest_rebound_to_another_baseline(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    baseline, candidate_set, _, routing_path = _persist_routing_fixture(
        tmp_path,
        monkeypatch,
        target_count=1,
        edge=("B", "A", 12.345),
    )
    manifest_path = routing_path / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["baseline_analysis_id"] = "rebound-analysis"
    manifest["baseline_contract"]["baseline_analysis_id"] = "rebound-analysis"
    manifest_path.write_text(
        json.dumps(manifest, indent=2, sort_keys=True),
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="does not match the selected baseline"):
        load_routing_result(
            STUDY_AREA_ID,
            routing_path.name,
            candidate_set,
            baseline.contract,
        )


@pytest.mark.parametrize("corruption", ["parquet", "manifest_checksum"])
def test_routing_reload_rejects_corrupted_file_or_manifest_checksum(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    corruption: str,
) -> None:
    baseline, candidate_set, _, routing_path = _persist_routing_fixture(
        tmp_path,
        monkeypatch,
        target_count=1,
        edge=("B", "A", 12.345),
    )
    relations_path = routing_path / "relations.parquet"
    if corruption == "parquet":
        with relations_path.open("ab") as artifact:
            artifact.write(b"corrupt")
    else:
        manifest_path = routing_path / "manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["file_checksums"]["relations.parquet"] = "0" * 64
        manifest_path.write_text(
            json.dumps(manifest, indent=2, sort_keys=True),
            encoding="utf-8",
        )

    with pytest.raises(ValueError, match="missing or changed"):
        load_routing_result(
            STUDY_AREA_ID,
            routing_path.name,
            candidate_set,
            baseline.contract,
        )


def test_routing_reload_rejects_invalid_relation_schema(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    baseline, candidate_set, _, routing_path = _persist_routing_fixture(
        tmp_path,
        monkeypatch,
        target_count=1,
        edge=("B", "A", 12.345),
    )
    relations_path = routing_path / "relations.parquet"
    pd.read_parquet(relations_path).drop(columns=["total_travel_time_s"]).to_parquet(
        relations_path,
        index=False,
    )
    _refresh_routing_manifest_checksum(routing_path, "relations.parquet")

    with pytest.raises(ValueError, match="invalid routing schema"):
        load_routing_result(
            STUDY_AREA_ID,
            routing_path.name,
            candidate_set,
            baseline.contract,
        )


def test_routing_reload_rejects_unchecksummed_persisted_file(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    baseline, candidate_set, _, routing_path = _persist_routing_fixture(
        tmp_path,
        monkeypatch,
        target_count=1,
        edge=("B", "A", 12.345),
    )
    (routing_path / "extra-routing-data.bin").write_bytes(b"untracked data")

    with pytest.raises(ValueError, match="missing or unchecksummed"):
        load_routing_result(
            STUDY_AREA_ID,
            routing_path.name,
            candidate_set,
            baseline.contract,
        )


def test_routing_reload_rejects_missing_completion_record(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    baseline, candidate_set, _, routing_path = _persist_routing_fixture(
        tmp_path,
        monkeypatch,
        target_count=2,
        edge=("A", "B", 12.345),
        route_anchor="a",
    )
    status_path = routing_path / "candidate-status.parquet"
    pd.read_parquet(status_path).iloc[:1].to_parquet(status_path, index=False)
    _refresh_routing_manifest_checksum(routing_path, "candidate-status.parquet")

    with pytest.raises(ValueError, match="completion records do not match"):
        load_routing_result(
            STUDY_AREA_ID,
            routing_path.name,
            candidate_set,
            baseline.contract,
        )


def test_routing_reload_rejects_inconsistent_completion_counts(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    baseline, candidate_set, _, routing_path = _persist_routing_fixture(
        tmp_path,
        monkeypatch,
        target_count=1,
        edge=("B", "A", 12.345),
    )
    status_path = routing_path / "candidate-status.parquet"
    status = pd.read_parquet(status_path)
    status.loc[0, "reachable_pair_count"] = 0
    status.loc[0, "unreachable_pair_count"] = len(candidate_set.routing_demands)
    status.to_parquet(status_path, index=False)
    _refresh_routing_manifest_checksum(routing_path, "candidate-status.parquet")

    with pytest.raises(ValueError, match="completion count does not match"):
        load_routing_result(
            STUDY_AREA_ID,
            routing_path.name,
            candidate_set,
            baseline.contract,
        )


def test_routing_store_rejects_connector_speed_that_conflicts_with_baseline(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    baseline, candidate_set, routed, _ = _persist_routing_fixture(
        tmp_path,
        monkeypatch,
        target_count=1,
        edge=("B", "A", 12.345),
    )
    conflicting = CandidateRoutingResult(
        relations=routed.relations,
        completions=routed.completions,
        routed_candidate_ids=routed.routed_candidate_ids,
        demand_cell_ids=routed.demand_cell_ids,
        connector_speed_mps=2.0,
    )

    with pytest.raises(ValueError, match="conflicts with the baseline"):
        store_routing_result(baseline.contract, candidate_set, conflicting)


def test_routing_reload_rejects_manifest_connector_speed_conflict(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    baseline, candidate_set, _, routing_path = _persist_routing_fixture(
        tmp_path,
        monkeypatch,
        target_count=1,
        edge=("B", "A", 12.345),
    )
    manifest = json.loads((routing_path / "manifest.json").read_text(encoding="utf-8"))
    manifest["connector_speed_mps"] = 2.0
    manifest["routing_configuration"]["connector_speed_mps"] = 2.0
    (routing_path / "manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True),
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="conflicts with the baseline"):
        load_routing_result(
            STUDY_AREA_ID,
            routing_path.name,
            candidate_set,
            baseline.contract,
        )


@pytest.mark.parametrize(
    ("field", "message"),
    [
        ("candidate_connector_travel_time_s", "Candidate connector time"),
        ("demand_connector_travel_time_s", "Demand connector time"),
    ],
)
def test_routing_reload_rejects_connector_time_not_derived_from_snap_distance(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    field: str,
    message: str,
) -> None:
    baseline, candidate_set, _, routing_path = _persist_routing_fixture(
        tmp_path,
        monkeypatch,
        target_count=1,
        edge=("B", "A", 12.345),
    )
    relation_path = routing_path / "relations.parquet"
    relations = pd.read_parquet(relation_path)
    relations.loc[0, field] += 0.25
    relations.loc[0, "total_travel_time_s"] += 0.25
    relations.to_parquet(relation_path, index=False)
    _refresh_routing_manifest_checksum(routing_path, "relations.parquet")

    with pytest.raises(ValueError, match=message):
        load_routing_result(
            STUDY_AREA_ID,
            routing_path.name,
            candidate_set,
            baseline.contract,
        )


def test_routing_reload_rejects_wrong_algorithm_and_input_identities(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    baseline, candidate_set, _, routing_path = _persist_routing_fixture(
        tmp_path,
        monkeypatch,
        target_count=1,
        edge=("B", "A", 12.345),
    )
    wrong_algorithm = "different-routing-version"
    _update_routing_manifest(
        routing_path,
        {
            "routing_algorithm_version": wrong_algorithm,
            "software_model_version": wrong_algorithm,
            "routing_configuration": {
                "algorithm_version": wrong_algorithm,
                "connector_speed_mps": 1.4,
                "threshold_minutes": candidate_set.parameters.threshold_minutes,
                "graph_source_sha256": baseline.contract.dataset_checksums["roads.graphml"],
            },
        },
    )
    with pytest.raises(ValueError, match="configuration or input identity"):
        load_routing_result(
            STUDY_AREA_ID,
            routing_path.name,
            candidate_set,
            baseline.contract,
        )

    _update_routing_manifest(
        routing_path,
        {
            "routing_algorithm_version": "directed-demand-to-site-v1",
            "software_model_version": "directed-demand-to-site-v1",
            "routing_configuration": {
                "algorithm_version": "directed-demand-to-site-v1",
                "connector_speed_mps": 1.4,
                "threshold_minutes": candidate_set.parameters.threshold_minutes,
                "graph_source_sha256": baseline.contract.dataset_checksums["roads.graphml"],
            },
            "candidate_artifact_sha256": "0" * 64,
        },
    )
    with pytest.raises(ValueError, match="configuration or input identity"):
        load_routing_result(
            STUDY_AREA_ID,
            routing_path.name,
            candidate_set,
            baseline.contract,
        )

    _update_routing_manifest(
        routing_path,
        {
            "candidate_artifact_sha256": json.loads(
                (routing_path / "manifest.json").read_text(encoding="utf-8")
            )["candidate_artifact_sha256"],
            "graph_source_sha256": "1" * 64,
        },
    )
    with pytest.raises(ValueError, match="baseline contract does not reconcile"):
        load_routing_result(
            STUDY_AREA_ID,
            routing_path.name,
            candidate_set,
            baseline.contract,
        )


@pytest.mark.parametrize(
    "field",
    [
        "candidate_count",
        "eligible_demand_count",
        "reachable_relation_count",
        "completion_record_count",
    ],
)
def test_routing_reload_rejects_inconsistent_manifest_counts(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    field: str,
) -> None:
    baseline, candidate_set, _, routing_path = _persist_routing_fixture(
        tmp_path,
        monkeypatch,
        target_count=1,
        edge=("B", "A", 12.345),
    )
    manifest = json.loads((routing_path / "manifest.json").read_text(encoding="utf-8"))
    manifest[field] += 1
    (routing_path / "manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True),
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="counts or identifiers"):
        load_routing_result(
            STUDY_AREA_ID,
            routing_path.name,
            candidate_set,
            baseline.contract,
        )


@pytest.mark.parametrize("contradictory", [False, True])
def test_routing_reload_rejects_duplicate_or_contradictory_completions(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    contradictory: bool,
) -> None:
    baseline, candidate_set, _, routing_path = _persist_routing_fixture(
        tmp_path,
        monkeypatch,
        target_count=1,
        edge=("B", "A", 12.345),
    )
    status_path = routing_path / "candidate-status.parquet"
    status = pd.read_parquet(status_path)
    duplicate = status.iloc[[0]].copy()
    if contradictory:
        duplicate.loc[:, "status"] = "uncomputed"
        duplicate.loc[:, "reachable_pair_count"] = 0
        duplicate.loc[:, "unreachable_pair_count"] = 0
    pd.concat([status, duplicate], ignore_index=True).to_parquet(
        status_path,
        index=False,
    )
    _refresh_routing_manifest_checksum(routing_path, "candidate-status.parquet")

    with pytest.raises(ValueError, match="completion records do not match"):
        load_routing_result(
            STUDY_AREA_ID,
            routing_path.name,
            candidate_set,
            baseline.contract,
        )


def test_routing_reload_rejects_self_consistent_but_semantically_wrong_connectors(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    baseline, candidate_set, _, routing_path = _persist_routing_fixture(
        tmp_path,
        monkeypatch,
        target_count=1,
        edge=("B", "A", 12.345),
    )
    relation_path = routing_path / "relations.parquet"
    relations = pd.read_parquet(relation_path)
    relations.loc[0, "candidate_connector_travel_time_s"] += 0.5
    relations.loc[0, "demand_connector_travel_time_s"] += 0.25
    relations.loc[0, "total_travel_time_s"] += 0.75
    relations.to_parquet(relation_path, index=False)
    _refresh_routing_manifest_checksum(routing_path, "relations.parquet")

    with pytest.raises(ValueError, match="Candidate connector time"):
        load_routing_result(
            STUDY_AREA_ID,
            routing_path.name,
            candidate_set,
            baseline.contract,
        )


def test_reloaded_sparse_routing_distinguishes_unreachable_and_uncomputed_pairs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    baseline, candidate_set, _, routing_path = _persist_routing_fixture(
        tmp_path,
        monkeypatch,
        target_count=2,
        edge=("A", "B", 12.345),
        route_anchor="a",
    )
    routing = load_routing_result(
        STUDY_AREA_ID,
        routing_path.name,
        candidate_set,
        baseline.contract,
    )
    candidate_a = next(
        item for item in candidate_set.candidates if item.anchor_cell_id == "a"
    )
    candidate_b = next(
        item for item in candidate_set.candidates if item.anchor_cell_id == "b"
    )

    assert classify_pair_status(
        candidate_a.candidate_id,
        "b",
        routing,
        "snapped",
        CandidateEligibility.ELIGIBLE,
    ) == CandidatePairStatus.UNREACHABLE
    assert classify_pair_status(
        candidate_b.candidate_id,
        "a",
        routing,
        "snapped",
        CandidateEligibility.ELIGIBLE,
    ) == CandidatePairStatus.UNCOMPUTED


def test_fractional_routing_time_precision_survives_reload(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    baseline, candidate_set, routed, routing_path = _persist_routing_fixture(
        tmp_path,
        monkeypatch,
        target_count=1,
        edge=("B", "A", 12.345),
    )
    reloaded = load_routing_result(
        STUDY_AREA_ID,
        routing_path.name,
        candidate_set,
        baseline.contract,
    )
    relation = next(item for item in reloaded.relations if item.demand_cell_id == "b")

    assert relation.network_travel_time_s == pytest.approx(12.345)
    assert relation.candidate_connector_travel_time_s == pytest.approx(0.0)
    assert relation.demand_connector_travel_time_s == pytest.approx(4.0 / 1.4)
    assert relation.total_travel_time_s == pytest.approx(12.345 + 4.0 / 1.4)
    assert reloaded.relations == routed.relations
