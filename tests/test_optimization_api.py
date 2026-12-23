"""HTTP API tests for optimization input, validation, execution, and retrieval."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
import scipy
from fastapi.testclient import TestClient

from app.api import optimization as optimization_api
from app.domain.study_area import StudyArea
from app.main import app
from app.optimization.schemas import (
    CandidateEligibility,
    CandidateRoutingStatus,
    MCLPSolution,
    SelectedOptimizationSite,
)
from app.optimization.solution_storage import store_mclp_solution
from app.optimization.solver import solution_identity

STUDY_AREA_ID = "test-area"
BASELINE_ID = "baseline-01"
CANDIDATE_SET_ID = "a" * 24
ROUTING_ID = "b" * 24
CANDIDATE_ID = "c" * 24
INPUT_CHECKSUMS = {
    "baseline_cells_sha256": "d" * 64,
    "candidate_set_sha256": "e" * 64,
    "routing_relation_sha256": "f" * 64,
}
SOURCE_CHECKSUMS = {
    "facilities.geojson": "1" * 64,
    "population.tif": "2" * 64,
    "roads.graphml": "3" * 64,
}


def _request_body() -> dict[str, object]:
    return {
        "study_area_id": STUDY_AREA_ID,
        "baseline_id": BASELINE_ID,
        "candidate_set_id": CANDIDATE_SET_ID,
        "routing_relation_id": ROUTING_ID,
        "p": 1,
        "threshold_seconds": 900.0,
    }


def _area() -> StudyArea:
    return StudyArea(
        study_area_id=STUDY_AREA_ID,
        country_name="Test Country",
        iso_country_code="GB",
        administrative_region="Test Area",
        projected_crs="EPSG:32630",
    )


def _solution() -> MCLPSolution:
    scipy_version = scipy.__version__
    solution_id = solution_identity(
        BASELINE_ID,
        CANDIDATE_SET_ID,
        ROUTING_ID,
        1,
        900,
        INPUT_CHECKSUMS,
        scipy_version,
    )
    return MCLPSolution(
        solution_id=solution_id,
        baseline_id=BASELINE_ID,
        candidate_set_id=CANDIDATE_SET_ID,
        routing_relation_id=ROUTING_ID,
        p=1,
        selected_site_count=1,
        selected_candidate_ids=(CANDIDATE_ID,),
        selected_sites=(
            SelectedOptimizationSite(
                candidate_id=CANDIDATE_ID,
                longitude=-1.2,
                latitude=52.3,
            ),
        ),
        threshold_seconds=900,
        solver_status="optimal",
        solver_status_code=0,
        solver_status_message="Optimization terminated successfully.",
        objective_value=30,
        baseline_modeled_population=100,
        baseline_covered_population=25,
        newly_covered_population=30,
        total_covered_population_after_optimization=55,
        baseline_coverage_percent_of_modeled_population=25,
        newly_covered_percent_of_modeled_population=30,
        total_coverage_percent_of_modeled_population=55,
        coverage_gain_percentage_points=30,
        coverage_gain_percent_of_baseline_covered_population=120,
        scipy_version=scipy_version,
        python_version="3.12.6",
        algorithm_version="binary-mclp-v1",
        input_checksums=INPUT_CHECKSUMS,
        source_dataset_checksums=SOURCE_CHECKSUMS,
        feasibility_note="Hypothetical locations only.",
    )


def _api_artifacts() -> tuple[object, object, object]:
    contract = SimpleNamespace(
        study_area_id=STUDY_AREA_ID,
        baseline_analysis_id=BASELINE_ID,
        baseline_label="Modeled mapped-facility baseline",
        data_classification="real",
        facility_types=("hospital",),
        selected_mapped_facility_count=1,
        source_created_at="2026-01-01T00:00:00+00:00",
        captured_at="2026-01-02T00:00:00+00:00",
        source_road_crs="EPSG:4326",
        metric_crs="EPSG:32630",
        dataset_checksums=SOURCE_CHECKSUMS,
    )
    baseline = SimpleNamespace(contract=contract)
    candidate = SimpleNamespace(
        candidate_id=CANDIDATE_ID,
        eligibility_status=CandidateEligibility.ELIGIBLE,
    )
    candidate_set = SimpleNamespace(
        candidate_set_id=CANDIDATE_SET_ID,
        candidates=(candidate,),
        routing_demands=(object(),),
        parameters=SimpleNamespace(
            threshold_minutes=15,
            target_candidate_count=1,
            maximum_snap_distance_m=2000.0,
            minimum_spacing_m=None,
            metric_crs="EPSG:32630",
        ),
    )
    completion = SimpleNamespace(
        candidate_id=CANDIDATE_ID,
        status=CandidateRoutingStatus.COMPLETE,
    )
    routing = SimpleNamespace(
        algorithm_version="directed-demand-to-site-v1",
        connector_speed_mps=1.4,
        demand_cell_ids=("demand-1",),
        routed_candidate_ids=(CANDIDATE_ID,),
        completions=(completion,),
        relations=(object(),),
    )
    return baseline, candidate_set, routing


@pytest.fixture
def configured_api(monkeypatch: pytest.MonkeyPatch):
    baseline, candidate_set, routing = _api_artifacts()
    monkeypatch.setattr(optimization_api, "get_study_area", lambda _: _area())
    monkeypatch.setattr(
        optimization_api,
        "_load_scenario_artifacts",
        lambda *_: (baseline, candidate_set, routing),
    )
    monkeypatch.setattr(
        optimization_api.optimization_solver,
        "_validate_inputs",
        lambda *_: ({}, {}, INPUT_CHECKSUMS, 100.0, 25.0),
    )
    return baseline, candidate_set, routing


def test_optimization_inputs_discovery_lists_compatible_provenance(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    baseline, candidate_set, routing = _api_artifacts()
    monkeypatch.setattr(optimization_api.data_storage, "DATA_ROOT", tmp_path)
    monkeypatch.setattr(optimization_api, "get_study_area", lambda _: _area())
    monkeypatch.setattr(optimization_api, "capture_baseline", lambda *_: baseline)
    monkeypatch.setattr(optimization_api, "load_candidate_set", lambda *_: candidate_set)
    monkeypatch.setattr(optimization_api, "load_routing_result", lambda *_: routing)
    optimization_root = (
        tmp_path
        / "processed"
        / STUDY_AREA_ID
        / "optimization"
    )
    (optimization_root / "baselines" / BASELINE_ID).mkdir(parents=True)
    (optimization_root / "candidate-sets" / CANDIDATE_SET_ID).mkdir(parents=True)
    route_directory = optimization_root / "routing-relations" / ROUTING_ID
    route_directory.mkdir(parents=True)
    (route_directory / "manifest.json").write_text(
        json.dumps({"artifact_version": 2, "candidate_set_id": CANDIDATE_SET_ID}),
        encoding="utf-8",
    )

    with TestClient(app) as client:
        response = client.get(
            "/api/optimization/inputs",
            params={"study_area_id": STUDY_AREA_ID},
        )

    assert response.status_code == 200
    payload = response.json()
    assert payload["study_area"]["study_area_id"] == STUDY_AREA_ID
    assert payload["baselines"][0]["baseline_id"] == BASELINE_ID
    candidate_info = payload["baselines"][0]["candidate_sets"][0]
    assert candidate_info["candidate_set_id"] == CANDIDATE_SET_ID
    assert candidate_info["minimum_compatible_threshold_seconds"] == 900
    assert candidate_info["routing_relations"][0]["routing_relation_id"] == ROUTING_ID
    assert candidate_info["routing_relations"][0]["compatible"] is True
    assert "C:\\Users" not in response.text


def test_valid_scenario_validation_does_not_run_solver(
    configured_api,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        optimization_api.optimization_solver,
        "solve_and_store_mclp",
        lambda *_: pytest.fail("validation must not execute the solver"),
    )

    with TestClient(app) as client:
        response = client.post("/api/optimization/validate", json=_request_body())

    assert response.status_code == 200
    assert response.json()["status"] == "valid"
    assert response.json()["eligible_candidate_count"] == 1
    assert response.json()["minimum_compatible_threshold_seconds"] == 900


@pytest.mark.parametrize(
    ("field", "value"),
    [("p", 0), ("p", True), ("threshold_seconds", -0.1), ("threshold_seconds", True)],
)
def test_scenario_rejects_invalid_p_and_threshold(
    field: str,
    value: object,
) -> None:
    body = _request_body()
    body[field] = value
    with TestClient(app) as client:
        response = client.post("/api/optimization/validate", json=body)
    assert response.status_code == 422


def test_validation_reports_missing_artifacts(
    configured_api,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        optimization_api,
        "_load_scenario_artifacts",
        lambda *_: (_ for _ in ()).throw(FileNotFoundError),
    )

    with TestClient(app) as client:
        response = client.post("/api/optimization/validate", json=_request_body())

    assert response.status_code == 404
    assert response.json()["detail"]["code"] == "missing_artifact"


@pytest.mark.parametrize(
    ("solver_error", "status_code", "error_code"),
    [
        (
            "Candidate set identity does not match the selected baseline",
            409,
            "provenance_mismatch",
        ),
        (
            "Every eligible candidate must have complete routing before optimization",
            409,
            "incomplete_routing",
        ),
        (
            "threshold_seconds cannot be lower than the candidate-set generation threshold",
            422,
            "incompatible_threshold",
        ),
    ],
)
def test_validation_maps_provenance_routing_and_threshold_errors(
    configured_api,
    monkeypatch: pytest.MonkeyPatch,
    solver_error: str,
    status_code: int,
    error_code: str,
) -> None:
    def reject(*_args):
        raise ValueError(solver_error)

    monkeypatch.setattr(optimization_api.optimization_solver, "_validate_inputs", reject)

    with TestClient(app) as client:
        response = client.post("/api/optimization/validate", json=_request_body())

    assert response.status_code == status_code
    assert response.json()["detail"]["code"] == error_code


def test_execution_persists_solution_and_retrieval_revalidates_it(
    configured_api,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    solution = _solution()
    processed_directory = tmp_path / "processed" / STUDY_AREA_ID
    processed_directory.mkdir(parents=True)
    monkeypatch.setattr(optimization_api.data_storage, "DATA_ROOT", tmp_path)
    monkeypatch.setattr(
        "app.optimization.solution_storage.study_area_directory",
        lambda _: processed_directory,
    )

    def solve_and_persist(*args):
        assert args == (
            STUDY_AREA_ID,
            BASELINE_ID,
            CANDIDATE_SET_ID,
            ROUTING_ID,
            1,
            900.0,
        )
        store_mclp_solution(STUDY_AREA_ID, solution)
        return solution

    monkeypatch.setattr(
        optimization_api.optimization_solver,
        "solve_and_store_mclp",
        solve_and_persist,
    )
    with TestClient(app) as client:
        execute_response = client.post("/api/optimization/solve", json=_request_body())
        retrieve_response = client.get(
            f"/api/optimization/solutions/{solution.solution_id}",
            params={"study_area_id": STUDY_AREA_ID},
        )

    assert execute_response.status_code == 200
    assert execute_response.json()["solution_id"] == solution.solution_id
    assert execute_response.json()["newly_covered_population"] == 30
    assert (processed_directory / "optimization" / "solutions" / solution.solution_id).is_dir()
    assert retrieve_response.status_code == 200
    assert retrieve_response.json()["selected_sites"][0]["candidate_id"] == CANDIDATE_ID
    assert retrieve_response.json()["solver_status"] == "optimal"


def test_solution_retrieval_rejects_corrupted_solution(
    configured_api,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    solution = _solution()
    processed_directory = tmp_path / "processed" / STUDY_AREA_ID
    processed_directory.mkdir(parents=True)
    monkeypatch.setattr(optimization_api.data_storage, "DATA_ROOT", tmp_path)
    monkeypatch.setattr(
        "app.optimization.solution_storage.study_area_directory",
        lambda _: processed_directory,
    )
    artifact_directory = store_mclp_solution(STUDY_AREA_ID, solution)
    result_path = artifact_directory / "solution.json"
    result_path.write_text(result_path.read_text(encoding="utf-8") + " ", encoding="utf-8")

    with TestClient(app) as client:
        response = client.get(
            f"/api/optimization/solutions/{solution.solution_id}",
            params={"study_area_id": STUDY_AREA_ID},
        )

    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "corrupted_solution"


def test_solve_reports_missing_inputs_and_solver_failures(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with TestClient(app) as client:
        monkeypatch.setattr(
            optimization_api.optimization_solver,
            "solve_and_store_mclp",
            lambda *_: (_ for _ in ()).throw(FileNotFoundError),
        )
        missing = client.post("/api/optimization/solve", json=_request_body())
        monkeypatch.setattr(
            optimization_api.optimization_solver,
            "solve_and_store_mclp",
            lambda *_: (_ for _ in ()).throw(RuntimeError),
        )
        failed = client.post("/api/optimization/solve", json=_request_body())

    assert missing.status_code == 404
    assert missing.json()["detail"]["code"] == "missing_artifact"
    assert failed.status_code == 500
    assert failed.json()["detail"]["code"] == "solver_failure"
