"""MCLP solver correctness, provenance, and artifact-integrity tests."""

import hashlib
import json
from pathlib import Path

import geopandas as gpd
import pytest
from shapely.geometry import Point, box

from app.optimization.baseline import BaselineSnapshot
from app.optimization.candidates import CandidateGenerationResult, candidate_set_identity
from app.optimization.routing import ROUTING_ALGORITHM_VERSION, CandidateRoutingResult
from app.optimization.schemas import (
    BaselineContract,
    CandidateEligibility,
    CandidateGenerationParameters,
    CandidatePairStatus,
    CandidateRecord,
    CandidateRoutingCompletion,
    CandidateRoutingDemand,
    CandidateRoutingRecord,
    CandidateRoutingStatus,
    CandidateSupportRecord,
)
from app.optimization.solution_storage import load_mclp_solution, store_mclp_solution
from app.optimization.solver import solve_mclp

STUDY_AREA_ID = "test-area"
BASELINE_ID = "baseline-01"
CANDIDATE_IDS = ("a" * 24, "b" * 24, "c" * 24)
DATASET_CHECKSUMS = {
    "facilities.geojson": "a" * 64,
    "population.tif": "b" * 64,
    "roads.graphml": "c" * 64,
}


def _routing_id(candidate_set_id: str, routing: CandidateRoutingResult) -> str:
    value = {
        "algorithm_version": routing.algorithm_version,
        "candidate_set_id": candidate_set_id,
        "connector_speed_mps": routing.connector_speed_mps,
        "demand_cell_ids": list(routing.demand_cell_ids),
        "routed_candidate_ids": list(routing.routed_candidate_ids),
    }
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()[:24]


def _fixture(
    tmp_path: Path,
    *,
    empty_candidates: bool = False,
    empty_demands: bool = False,
    no_reachable_pairs: bool = False,
    incomplete_candidate_id: str | None = None,
) -> tuple[BaselineSnapshot, CandidateGenerationResult, CandidateRoutingResult, str]:
    contract = BaselineContract(
        contract_version="1",
        study_area_id=STUDY_AREA_ID,
        baseline_analysis_id=BASELINE_ID,
        baseline_label="Modeled mapped-facility baseline",
        data_classification="synthetic",
        facility_types=("hospital",),
        selected_mapped_facility_count=1,
        dataset_checksums=DATASET_CHECKSUMS,
        analysis_parameters={"connector_speed_mps": 1.4},
        source_road_crs="EPSG:4326",
        metric_crs="EPSG:32629",
        baseline_cells_sha256="d" * 64,
        source_created_at="2026-01-01T00:00:00+00:00",
        captured_at="2026-01-02T00:00:00+00:00",
    )
    cells = gpd.GeoDataFrame(
        [
            {
                "cell_id": "baseline-covered",
                "study_area_id": STUDY_AREA_ID,
                "analysis_id": BASELINE_ID,
                "population": 50.0,
                "reachability_status": "reachable",
                "snapping_status": "snapped",
                "road_node": "base",
                "snapping_distance_m": 0.0,
                "total_travel_time_s": 600.0,
            },
            *(
                {
                    "cell_id": cell_id,
                    "study_area_id": STUDY_AREA_ID,
                    "analysis_id": BASELINE_ID,
                    "population": population,
                    "reachability_status": "unreachable",
                    "snapping_status": "snapped",
                    "road_node": cell_id,
                    "snapping_distance_m": 0.0,
                    "total_travel_time_s": None,
                }
                for cell_id, population in (("d1", 10.0), ("d2", 20.0), ("d3", 30.0))
            ),
        ],
        geometry=[
            box(-6.51 + index * 0.001, 32.1, -6.509 + index * 0.001, 32.101) for index in range(4)
        ],
        crs="EPSG:4326",
    )
    baseline = BaselineSnapshot(contract, tmp_path, cells)
    parameters = CandidateGenerationParameters(
        threshold_minutes=15,
        target_candidate_count=3,
        maximum_snap_distance_m=2000.0,
        metric_crs="EPSG:32629",
    )
    candidate_set_id = candidate_set_identity(
        STUDY_AREA_ID,
        BASELINE_ID,
        contract.baseline_cells_sha256,
        DATASET_CHECKSUMS,
        parameters,
    )
    demands = (
        ()
        if empty_demands
        else (
            CandidateRoutingDemand(
                demand_cell_id="d1",
                population=10,
                graph_node_id="d1",
                snapping_distance_m=0,
            ),
            CandidateRoutingDemand(
                demand_cell_id="d2",
                population=20,
                graph_node_id="d2",
                snapping_distance_m=0,
            ),
            CandidateRoutingDemand(
                demand_cell_id="d3",
                population=30,
                graph_node_id="d3",
                snapping_distance_m=0,
            ),
        )
    )
    candidates = (
        ()
        if empty_candidates
        else tuple(
            CandidateRecord(
                candidate_id=candidate_id,
                candidate_set_id=candidate_set_id,
                candidate_algorithm_version="weighted-medoid-v1",
                source_baseline_analysis_id=BASELINE_ID,
                anchor_cell_id=f"anchor-{index}",
                anchor_longitude=-6.5 + index * 0.001,
                anchor_latitude=32.1,
                longitude=-6.5 + index * 0.001,
                latitude=32.1,
                graph_node_id=f"node-{index}",
                graph_node_longitude=-6.5 + index * 0.001,
                graph_node_latitude=32.1,
                snap_distance_m=0,
                snapping_status="snapped",
                support_population=float(index + 1),
                supporting_demand_cell_count=1,
                threshold_minutes=15,
                requested_candidate_count=3,
                maximum_snap_distance_m=2000,
                max_iterations=10,
                metric_crs="EPSG:32629",
                eligibility_status=CandidateEligibility.ELIGIBLE,
            )
            for index, candidate_id in enumerate(CANDIDATE_IDS)
        )
    )
    support = tuple(
        CandidateSupportRecord(
            candidate_id=candidate.candidate_id,
            demand_cell_id=demand.demand_cell_id,
            population=demand.population,
        )
        for candidate, demand in zip(candidates, demands, strict=False)
    )
    candidate_set = CandidateGenerationResult(
        candidate_set_id=candidate_set_id,
        candidates=candidates,
        support=support,
        routing_demands=demands,
        candidate_geometries=tuple(
            Point(candidate.longitude, candidate.latitude) for candidate in candidates
        ),
        summary={},
        parameters=parameters,
    )

    all_route_pairs = {
        CANDIDATE_IDS[0]: {"d1": 900.0, "d2": 901.0},
        CANDIDATE_IDS[1]: {"d2": 300.0, "d3": 100.0},
        CANDIDATE_IDS[2]: {"d1": 500.0, "d3": 600.0},
    }
    route_pairs = {
        candidate.candidate_id: all_route_pairs[candidate.candidate_id] for candidate in candidates
    }
    if no_reachable_pairs or empty_demands:
        route_pairs = {candidate_id: {} for candidate_id in route_pairs}
    if incomplete_candidate_id is not None:
        route_pairs[incomplete_candidate_id] = {}
    relations = tuple(
        CandidateRoutingRecord(
            candidate_id=candidate_id,
            demand_cell_id=demand_id,
            network_travel_time_s=travel_time,
            candidate_connector_travel_time_s=0,
            demand_connector_travel_time_s=0,
            total_travel_time_s=travel_time,
            reachability_status=CandidatePairStatus.REACHABLE,
        )
        for candidate_id in sorted(route_pairs)
        for demand_id, travel_time in sorted(route_pairs[candidate_id].items())
        if demand_id in {demand.demand_cell_id for demand in demands}
    )
    routed_ids = tuple(
        candidate_id
        for candidate_id in sorted(route_pairs)
        if candidate_id != incomplete_candidate_id
    )
    completions = tuple(
        CandidateRoutingCompletion(
            candidate_id=candidate.candidate_id,
            status=(
                CandidateRoutingStatus.UNCOMPUTED
                if candidate.candidate_id == incomplete_candidate_id
                else CandidateRoutingStatus.COMPLETE
            ),
            demand_cell_count=len(demands),
            reachable_pair_count=(
                0
                if candidate.candidate_id == incomplete_candidate_id
                else sum(item.candidate_id == candidate.candidate_id for item in relations)
            ),
            unreachable_pair_count=(
                0
                if candidate.candidate_id == incomplete_candidate_id
                else len(demands)
                - sum(item.candidate_id == candidate.candidate_id for item in relations)
            ),
        )
        for candidate in candidates
    )
    routing = CandidateRoutingResult(
        relations=relations,
        completions=completions,
        routed_candidate_ids=routed_ids,
        demand_cell_ids=tuple(sorted(demand.demand_cell_id for demand in demands)),
        connector_speed_mps=1.4,
        algorithm_version=ROUTING_ALGORITHM_VERSION,
    )
    return baseline, candidate_set, routing, _routing_id(candidate_set_id, routing)


def test_mclp_finds_known_optimum_and_counts_each_demand_once(tmp_path: Path) -> None:
    baseline, candidate_set, routing, routing_id = _fixture(tmp_path)

    result = solve_mclp(baseline, candidate_set, routing, routing_id, p=2, threshold_seconds=900)

    assert result.objective_value == 60
    assert result.newly_covered_population == 60
    assert result.selected_site_count == 2
    assert result.total_covered_population_after_optimization == 110
    assert result.baseline_covered_population == 50
    assert result.baseline_modeled_population == 110
    assert result.total_coverage_percent_of_modeled_population == pytest.approx(100)
    assert result.coverage_gain_percentage_points == pytest.approx(100 * 60 / 110)
    assert len(result.selected_sites) == len(set(result.selected_candidate_ids))


def test_baseline_covered_demand_is_excluded_and_threshold_is_inclusive(
    tmp_path: Path,
) -> None:
    baseline, candidate_set, routing, routing_id = _fixture(tmp_path)

    result = solve_mclp(baseline, candidate_set, routing, routing_id, p=1, threshold_seconds=900)

    assert result.baseline_covered_population == 50
    assert result.newly_covered_population == 50
    assert result.objective_value == 50
    assert "baseline-covered" not in {item.demand_cell_id for item in candidate_set.routing_demands}
    with pytest.raises(ValueError, match="cannot be lower than the candidate-set"):
        solve_mclp(baseline, candidate_set, routing, routing_id, p=1, threshold_seconds=899)


def test_p_is_a_maximum_and_may_exceed_available_candidates(tmp_path: Path) -> None:
    baseline, candidate_set, routing, routing_id = _fixture(tmp_path)

    result = solve_mclp(baseline, candidate_set, routing, routing_id, p=20, threshold_seconds=900)

    assert result.selected_site_count <= 3
    assert result.selected_site_count <= result.p
    assert result.newly_covered_population == 60
    with pytest.raises(ValueError, match="positive integer"):
        solve_mclp(baseline, candidate_set, routing, routing_id, p=0, threshold_seconds=900)


def test_incomplete_eligible_routing_is_rejected(tmp_path: Path) -> None:
    baseline, candidate_set, routing, routing_id = _fixture(
        tmp_path,
        incomplete_candidate_id=CANDIDATE_IDS[2],
    )

    with pytest.raises(ValueError, match="complete routing"):
        solve_mclp(baseline, candidate_set, routing, routing_id, p=1, threshold_seconds=900)


def test_routing_relation_id_provenance_mismatch_is_rejected(tmp_path: Path) -> None:
    baseline, candidate_set, routing, routing_id = _fixture(tmp_path)

    with pytest.raises(ValueError, match="Routing relation ID"):
        solve_mclp(
            baseline,
            candidate_set,
            routing,
            "f" * 24,
            p=1,
            threshold_seconds=900,
        )


@pytest.mark.parametrize(
    ("empty_candidates", "empty_demands"),
    [(True, False), (False, True), (True, True)],
)
def test_empty_candidate_or_demand_universe_returns_empty_optimum(
    tmp_path: Path,
    empty_candidates: bool,
    empty_demands: bool,
) -> None:
    baseline, candidate_set, routing, routing_id = _fixture(
        tmp_path,
        empty_candidates=empty_candidates,
        empty_demands=empty_demands,
    )

    result = solve_mclp(baseline, candidate_set, routing, routing_id, p=2, threshold_seconds=900)

    assert result.selected_candidate_ids == ()
    assert result.newly_covered_population == 0
    assert result.objective_value == 0
    assert result.solver_status == "optimal"


def test_no_reachable_demand_has_zero_gain(tmp_path: Path) -> None:
    baseline, candidate_set, routing, routing_id = _fixture(
        tmp_path,
        no_reachable_pairs=True,
    )

    result = solve_mclp(baseline, candidate_set, routing, routing_id, p=2, threshold_seconds=900)

    assert result.selected_candidate_ids == ()
    assert result.newly_covered_population == 0


def test_candidate_set_from_another_baseline_is_rejected(tmp_path: Path) -> None:
    baseline, candidate_set, routing, routing_id = _fixture(tmp_path)
    other_baseline = BaselineSnapshot(
        baseline.contract.model_copy(update={"baseline_analysis_id": "other-baseline"}),
        tmp_path,
        baseline.cells,
    )

    with pytest.raises(ValueError, match="Candidate set identity"):
        solve_mclp(other_baseline, candidate_set, routing, routing_id, p=1, threshold_seconds=900)


def test_repeated_execution_is_deterministic(tmp_path: Path) -> None:
    baseline, candidate_set, routing, routing_id = _fixture(tmp_path)

    first = solve_mclp(baseline, candidate_set, routing, routing_id, p=2, threshold_seconds=900)
    second = solve_mclp(baseline, candidate_set, routing, routing_id, p=2, threshold_seconds=900)

    assert first == second


def test_solution_artifact_round_trip_and_checksum_validation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    baseline, candidate_set, routing, routing_id = _fixture(tmp_path)
    result = solve_mclp(baseline, candidate_set, routing, routing_id, p=2, threshold_seconds=900)
    monkeypatch.setattr(
        "app.optimization.solution_storage.study_area_directory",
        lambda _: tmp_path / STUDY_AREA_ID,
    )

    artifact_directory = store_mclp_solution(STUDY_AREA_ID, result)
    assert load_mclp_solution(STUDY_AREA_ID, result.solution_id) == result
    manifest = json.loads((artifact_directory / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["artifact_type"] == "mclp_solution"
    assert manifest["file_checksums"]["solution.json"]

    solution_path = artifact_directory / "solution.json"
    solution_path.write_text(solution_path.read_text(encoding="utf-8") + " ", encoding="utf-8")
    with pytest.raises(ValueError, match="checksum"):
        load_mclp_solution(STUDY_AREA_ID, result.solution_id)
