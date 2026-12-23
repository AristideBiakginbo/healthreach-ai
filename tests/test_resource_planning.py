"""Focused tests for the Resource Planning page and API adapter."""

import asyncio
import json
from pathlib import Path

import pytest
import scipy
from fastapi.testclient import TestClient

from app.api.schemas import (
    OptimizationExecutionResponse,
    OptimizationInputsResponse,
    OptimizationScenarioRequest,
    OptimizationScenarioValidationResponse,
)
from app.main import app
from app.optimization.schemas import MCLPSolution, SelectedOptimizationSite
from app.optimization.solver import solution_identity
from app.ui import resource_planning_service as planning_service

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


def _scenario() -> OptimizationScenarioRequest:
    return OptimizationScenarioRequest(
        study_area_id=STUDY_AREA_ID,
        baseline_id=BASELINE_ID,
        candidate_set_id=CANDIDATE_SET_ID,
        routing_relation_id=ROUTING_ID,
        p=1,
        threshold_seconds=900,
    )


def _solution() -> MCLPSolution:
    scipy_version = scipy.__version__
    return MCLPSolution(
        solution_id=solution_identity(
            BASELINE_ID,
            CANDIDATE_SET_ID,
            ROUTING_ID,
            1,
            900,
            INPUT_CHECKSUMS,
            scipy_version,
        ),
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


def _input_payload() -> dict[str, object]:
    return {
        "study_area": {
            "study_area_id": STUDY_AREA_ID,
            "country_name": "Test Country",
            "iso_country_code": "GB",
            "data_availability": "validated",
        },
        "baselines": [
            {
                "baseline_id": BASELINE_ID,
                "compatible": True,
                "data_classification": "real",
                "selected_mapped_facility_count": 1,
                "dataset_checksums": {"facilities.geojson": "1" * 64},
                "candidate_sets": [
                    {
                        "candidate_set_id": CANDIDATE_SET_ID,
                        "compatible": True,
                        "threshold_minutes": 15,
                        "minimum_compatible_threshold_seconds": 900,
                        "candidate_count": 1,
                        "eligible_candidate_count": 1,
                        "routing_relations": [
                            {
                                "routing_relation_id": ROUTING_ID,
                                "compatible": True,
                                "reachable_pair_count": 1,
                                "algorithm_version": "directed-demand-to-site-v1",
                            },
                            {
                                "routing_relation_id": "e" * 24,
                                "compatible": False,
                            },
                        ],
                    },
                    {
                        "candidate_set_id": "f" * 24,
                        "compatible": False,
                    },
                ],
            },
            {
                "baseline_id": "baseline-incompatible",
                "compatible": False,
            },
        ],
    }


def test_resource_planning_page_is_registered_and_renders_limitations() -> None:
    with TestClient(app) as client:
        response = client.get("/resource-planning")

    assert response.status_code == 200
    for text in (
        "Resource Planning",
        "Run Optimization",
        "Compatible baseline",
        "Load saved solution",
        "hypothetical planning candidates",
        "Modeled population is an estimate",
        "missing mapped facilities do not prove absence",
        "human review and field validation",
        "clinical decision or diagnostic system",
    ):
        assert text in response.text
    assert '"aria-current":"page"' in response.text


def test_query_solution_id_is_available_after_page_refresh() -> None:
    solution = _solution()
    with TestClient(app) as client:
        response = client.get(
            "/resource-planning",
            params={
                "study_area_id": STUDY_AREA_ID,
                "solution_id": solution.solution_id,
            },
        )

    assert response.status_code == 200
    assert solution.solution_id in response.text


def test_input_discovery_filters_incompatible_artifacts() -> None:
    inputs = OptimizationInputsResponse.model_validate(_input_payload())
    baselines = planning_service.compatible_baselines(inputs)
    candidate_sets = planning_service.compatible_candidate_sets(baselines[0])
    routes = planning_service.compatible_routing_relations(candidate_sets[0])

    assert [baseline.baseline_id for baseline in baselines] == [BASELINE_ID]
    assert [candidate.candidate_set_id for candidate in candidate_sets] == [CANDIDATE_SET_ID]
    assert [route.routing_relation_id for route in routes] == [ROUTING_ID]
    assert (
        planning_service.compatible_baselines(
            OptimizationInputsResponse.model_validate(
                {
                    "study_area": _input_payload()["study_area"],
                    "baselines": [],
                }
            )
        )
        == ()
    )


def test_scenario_parameters_respect_site_count_and_minimum_threshold() -> None:
    request = planning_service.make_scenario_request(
        STUDY_AREA_ID,
        BASELINE_ID,
        CANDIDATE_SET_ID,
        ROUTING_ID,
        2.0,
        900.5,
        900,
    )
    assert request.p == 2
    assert request.threshold_seconds == 900.5

    with pytest.raises(ValueError, match="positive whole number"):
        planning_service.make_scenario_request(
            STUDY_AREA_ID,
            BASELINE_ID,
            CANDIDATE_SET_ID,
            ROUTING_ID,
            1.5,
            900,
            900,
        )
    with pytest.raises(ValueError, match="at least 900 seconds"):
        planning_service.make_scenario_request(
            STUDY_AREA_ID,
            BASELINE_ID,
            CANDIDATE_SET_ID,
            ROUTING_ID,
            1,
            899,
            900,
        )


def test_api_adapter_uses_same_origin_get_and_sanitizes_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    scripts: list[str] = []

    async def successful_request(script: str, *, timeout: float) -> dict[str, object]:
        scripts.append(script)
        assert timeout == 60.0
        if "/api/optimization/inputs?" in script:
            return {"status": 200, "body": _input_payload()}
        if "/api/data/catalog?" in script:
            return {
                "status": 200,
                "body": [
                    {
                        "dataset_id": "test-dataset",
                        "study_area_id": STUDY_AREA_ID,
                        "dataset_name": "Test dataset",
                        "source_organization": "Test source",
                        "classification": "synthetic",
                        "availability_status": "validated",
                    }
                ],
            }
        return {
            "status": 200,
            "body": [
                {
                    "study_area_id": STUDY_AREA_ID,
                    "country_name": "Test Country",
                    "iso_country_code": "GB",
                }
            ],
        }

    monkeypatch.setattr(planning_service.ui, "run_javascript", successful_request)
    areas = asyncio.run(planning_service.get_study_areas())
    assert areas[0].study_area_id == STUDY_AREA_ID
    assert 'fetch("/api/study-areas", options)' in scripts[0]
    assert '"method": "GET"' in scripts[0]
    inputs = asyncio.run(planning_service.get_optimization_inputs(STUDY_AREA_ID))
    assert inputs.study_area.study_area_id == STUDY_AREA_ID
    assert 'fetch("/api/optimization/inputs?study_area_id=test-area", options)' in scripts[1]
    assert asyncio.run(planning_service.get_data_classification(STUDY_AREA_ID)) == "synthetic"
    assert 'fetch("/api/data/catalog?study_area_id=test-area", options)' in scripts[2]

    async def failed_request(script: str, *, timeout: float) -> dict[str, object]:
        return {
            "status": 409,
            "body": {
                "detail": {
                    "code": "provenance_mismatch",
                    "message": "Internal path: C:\\private\\data",
                }
            },
        }

    monkeypatch.setattr(planning_service.ui, "run_javascript", failed_request)
    with pytest.raises(planning_service.ResourcePlanningApiError) as error:
        asyncio.run(planning_service.get_optimization_inputs(STUDY_AREA_ID))
    assert error.value.code == "provenance_mismatch"
    assert "private" not in error.value.message


def test_validation_execution_and_persisted_retrieval_use_existing_endpoints(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    solution = _solution()
    calls: list[tuple[str, str]] = []
    validation = OptimizationScenarioValidationResponse(
        study_area_id=STUDY_AREA_ID,
        baseline_id=BASELINE_ID,
        candidate_set_id=CANDIDATE_SET_ID,
        routing_relation_id=ROUTING_ID,
        p=1,
        threshold_seconds=900,
        candidate_count=1,
        eligible_candidate_count=1,
        routing_demand_count=1,
        minimum_compatible_threshold_seconds=900,
    )
    execution = OptimizationExecutionResponse.from_solution(solution)

    async def fake_request(
        method: str,
        path: str,
        payload: dict[str, object] | None = None,
    ) -> object:
        calls.append((method, path))
        if path == "/api/optimization/validate":
            assert payload is not None
            return validation.model_dump(mode="json")
        if path == "/api/optimization/solve":
            return execution.model_dump(mode="json")
        return solution.model_dump(mode="json")

    monkeypatch.setattr(planning_service, "request_api", fake_request)
    assert asyncio.run(planning_service.validate_scenario(_scenario())).status == "valid"
    solved = asyncio.run(planning_service.solve_scenario(_scenario()))
    loaded = asyncio.run(planning_service.retrieve_solution(STUDY_AREA_ID, solved.solution_id))

    assert loaded == solution
    assert calls == [
        ("POST", "/api/optimization/validate"),
        ("POST", "/api/optimization/solve"),
        (
            "GET",
            f"/api/optimization/solutions/{solution.solution_id}?study_area_id={STUDY_AREA_ID}",
        ),
    ]


def test_existing_facilities_and_hypothetical_sites_remain_distinct(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    boundary_path = tmp_path / "administrative.geojson"
    facilities_path = tmp_path / "facilities.geojson"
    boundary_path.write_text(
        json.dumps(
            {
                "type": "FeatureCollection",
                "crs": {
                    "type": "name",
                    "properties": {"name": "EPSG:4326"},
                },
                "features": [
                    {
                        "type": "Feature",
                        "geometry": {
                            "type": "Polygon",
                            "coordinates": [
                                [
                                    [-2, 51],
                                    [-1, 51],
                                    [-1, 52],
                                    [-2, 52],
                                    [-2, 51],
                                ]
                            ],
                        },
                        "properties": {},
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    facilities_path.write_text(
        json.dumps(
            {
                "type": "FeatureCollection",
                "crs": {
                    "type": "name",
                    "properties": {"name": "EPSG:4326"},
                },
                "features": [
                    {
                        "type": "Feature",
                        "geometry": {"type": "Point", "coordinates": [-1.5, 51.5]},
                        "properties": {
                            "name": "Mapped facility",
                            "facility_type": "hospital",
                        },
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        planning_service,
        "study_area_directory",
        lambda _: tmp_path,
    )

    map_data = planning_service.load_resource_map_data(
        STUDY_AREA_ID,
        selected_sites=((52.3, -1.2),),
        facility_types=("hospital",),
    )
    selected_sites = planning_service.selected_site_feature_collection(
        ((CANDIDATE_ID, -1.2, 52.3),)
    )

    facility_features = map_data.mapped_facilities["features"]
    selected_features = selected_sites["features"]
    assert map_data.boundary is not None
    assert map_data.mapped_facility_count == 1
    assert map_data.facility_types == ("hospital",)
    assert facility_features[0]["properties"]["category"] == "mapped_facility"
    assert selected_features[0]["properties"]["category"] == "hypothetical_selected_site"
    assert facility_features[0]["geometry"] != selected_features[0]["geometry"]

    filtered_map = planning_service.load_resource_map_data(
        STUDY_AREA_ID,
        facility_types=("clinic",),
    )
    assert filtered_map.mapped_facility_count == 0


def test_missing_map_layers_fall_back_to_saved_site_coordinates(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(planning_service, "study_area_directory", lambda _: tmp_path)

    map_data = planning_service.load_resource_map_data(
        STUDY_AREA_ID,
        selected_sites=((52.3, -1.2),),
    )

    assert map_data.boundary is None
    assert map_data.mapped_facility_count == 0
    assert map_data.center == (52.3, -1.2)
