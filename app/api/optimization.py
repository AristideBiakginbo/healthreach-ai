"""HTTP API for discovering, validating, and executing MCLP scenarios."""

import re
from pathlib import Path
from typing import NoReturn

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi import Path as PathParameter

import app.data_engineering.storage as data_storage
import app.optimization.solver as optimization_solver
import app.optimization.storage as optimization_storage
from app.api.schemas import (
    OptimizationBaselineMetadata,
    OptimizationCandidateSetMetadata,
    OptimizationExecutionResponse,
    OptimizationInputsResponse,
    OptimizationRoutingMetadata,
    OptimizationScenarioRequest,
    OptimizationScenarioValidationResponse,
    OptimizationStudyAreaMetadata,
)
from app.auth.dependencies import require_principal, require_study_area
from app.auth.models import Principal
from app.data_engineering.catalog import get_study_area
from app.domain.study_area import StudyArea
from app.optimization.baseline import BaselineSnapshot, capture_baseline
from app.optimization.candidates import CandidateGenerationResult
from app.optimization.routing import CandidateRoutingResult
from app.optimization.schemas import (
    CandidateEligibility,
    CandidateRoutingStatus,
    MCLPSolution,
)
from app.optimization.solution_storage import load_mclp_solution
from app.optimization.storage import load_candidate_set, load_routing_result

REQUIRE_PRINCIPAL = Depends(require_principal)

router = APIRouter(prefix="/api/optimization", tags=["optimization"])
STUDY_AREA_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,119}$")
BASELINE_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,119}$")
ARTIFACT_ID_PATTERN = re.compile(r"^[0-9a-f]{24}$")


def _http_error(status_code: int, code: str, message: str) -> NoReturn:
    raise HTTPException(
        status_code=status_code,
        detail={"code": code, "message": message},
    )


def _require_study_area(study_area_id: str) -> StudyArea:
    if not STUDY_AREA_PATTERN.fullmatch(study_area_id):
        _http_error(422, "invalid_study_area", "study_area_id has an invalid format.")
    study_area = get_study_area(study_area_id)
    if study_area is None:
        _http_error(404, "study_area_not_found", "The requested study area was not found.")
    return study_area


def _processed_directory(study_area_id: str) -> Path:
    return data_storage.DATA_ROOT / "processed" / study_area_id


def _raise_value_error(error: ValueError) -> NoReturn:
    message = str(error).casefold()
    if "cannot be lower than the candidate-set generation threshold" in message:
        _http_error(
            422,
            "incompatible_threshold",
            "threshold_seconds must be at least the candidate set's generation threshold.",
        )
    if "every eligible candidate must have complete routing" in message:
        _http_error(
            409,
            "incomplete_routing",
            "Routing is incomplete for at least one eligible candidate.",
        )
    if (
        "invalid format" in message
        or "p must be a positive integer" in message
        or "threshold_seconds must" in message
    ):
        _http_error(422, "invalid_parameter", "A scenario parameter is invalid.")
    if any(
        marker in message
        for marker in ("checksum", "manifest", "unreadable", "invalid schema", "corrupt")
    ):
        _http_error(
            409,
            "corrupted_artifact",
            "An optimization input failed its integrity or schema checks.",
        )
    _http_error(
        409,
        "provenance_mismatch",
        "The selected optimization artifacts have incompatible provenance.",
    )


def _load_routing(
    study_area_id: str,
    routing_relation_id: str,
    candidate_set: CandidateGenerationResult,
    baseline: BaselineSnapshot,
) -> CandidateRoutingResult:
    try:
        return load_routing_result(
            study_area_id,
            routing_relation_id,
            candidate_set,
            baseline.contract,
        )
    except ValueError:
        manifest_path = (
            _processed_directory(study_area_id)
            / "optimization"
            / "routing-relations"
            / routing_relation_id
            / "manifest.json"
        )
        manifest = optimization_storage._read_manifest(manifest_path)
        if manifest.get("artifact_version") != 1:
            raise
        return optimization_solver._load_legacy_v1_routing(
            study_area_id,
            routing_relation_id,
            candidate_set,
            baseline.contract,
            manifest,
        )


def _load_scenario_artifacts(
    study_area_id: str,
    baseline_id: str,
    candidate_set_id: str,
    routing_relation_id: str,
) -> tuple[BaselineSnapshot, CandidateGenerationResult, CandidateRoutingResult]:
    _require_study_area(study_area_id)
    if BASELINE_ID_PATTERN.fullmatch(baseline_id) is None:
        raise ValueError("baseline_id has an invalid format")
    if ARTIFACT_ID_PATTERN.fullmatch(candidate_set_id) is None:
        raise ValueError("candidate_set_id has an invalid format")
    if ARTIFACT_ID_PATTERN.fullmatch(routing_relation_id) is None:
        raise ValueError("routing_relation_id has an invalid format")
    baseline_directory = (
        _processed_directory(study_area_id) / "optimization" / "baselines" / baseline_id
    )
    if not baseline_directory.is_dir():
        raise FileNotFoundError("Selected baseline is unavailable")
    baseline = capture_baseline(study_area_id, baseline_id)
    candidate_set = load_candidate_set(
        study_area_id,
        candidate_set_id,
        baseline.contract,
    )
    routing = _load_routing(
        study_area_id,
        routing_relation_id,
        candidate_set,
        baseline,
    )
    return baseline, candidate_set, routing


def _routing_metadata(
    routing_id: str,
    candidate_set: CandidateGenerationResult,
    routing: CandidateRoutingResult,
) -> OptimizationRoutingMetadata:
    eligible_ids = {
        candidate.candidate_id
        for candidate in candidate_set.candidates
        if candidate.eligibility_status == CandidateEligibility.ELIGIBLE
    }
    completion_by_id = {item.candidate_id: item for item in routing.completions}
    complete_count = sum(
        item.status == CandidateRoutingStatus.COMPLETE for item in routing.completions
    )
    uncomputed_count = sum(
        item.status == CandidateRoutingStatus.UNCOMPUTED for item in routing.completions
    )
    ineligible_count = sum(
        item.status == CandidateRoutingStatus.INELIGIBLE for item in routing.completions
    )
    compatible = all(
        completion_by_id.get(candidate_id) is not None
        and completion_by_id[candidate_id].status == CandidateRoutingStatus.COMPLETE
        for candidate_id in eligible_ids
    )
    return OptimizationRoutingMetadata(
        routing_relation_id=routing_id,
        compatible=compatible,
        incompatibility_reason=None if compatible else "incomplete_routing",
        algorithm_version=routing.algorithm_version,
        connector_speed_mps=routing.connector_speed_mps,
        demand_cell_count=len(routing.demand_cell_ids),
        reachable_pair_count=len(routing.relations),
        candidate_count=len(candidate_set.candidates),
        eligible_candidate_count=len(eligible_ids),
        completed_candidate_count=complete_count,
        uncomputed_candidate_count=uncomputed_count,
        ineligible_candidate_count=ineligible_count,
    )


def _discover_inputs(study_area_id: str) -> OptimizationInputsResponse:
    study_area = _require_study_area(study_area_id)
    study_area_metadata = OptimizationStudyAreaMetadata(
        study_area_id=study_area.study_area_id,
        country_name=study_area.country_name,
        iso_country_code=study_area.iso_country_code,
        administrative_region=study_area.administrative_region,
        administrative_level=study_area.administrative_level,
        projected_crs=study_area.projected_crs,
        data_availability=study_area.data_availability.value,
    )
    processed_directory = _processed_directory(study_area_id)
    baseline_root = processed_directory / "optimization" / "baselines"
    if not baseline_root.is_dir():
        return OptimizationInputsResponse(study_area=study_area_metadata)

    baseline_metadata: list[OptimizationBaselineMetadata] = []
    for baseline_directory in sorted(baseline_root.iterdir()):
        if not baseline_directory.is_dir():
            continue
        baseline_id = baseline_directory.name
        try:
            baseline = capture_baseline(study_area_id, baseline_id)
        except (FileNotFoundError, OSError, ValueError):
            baseline_metadata.append(
                OptimizationBaselineMetadata(
                    baseline_id=baseline_id,
                    compatible=False,
                    incompatibility_reason="baseline_unavailable_or_provenance_mismatch",
                )
            )
            continue

        contract = baseline.contract
        candidate_metadata: list[OptimizationCandidateSetMetadata] = []
        candidate_root = processed_directory / "optimization" / "candidate-sets"
        if candidate_root.is_dir():
            for candidate_directory in sorted(candidate_root.iterdir()):
                if not candidate_directory.is_dir() or not ARTIFACT_ID_PATTERN.fullmatch(
                    candidate_directory.name
                ):
                    continue
                candidate_set_id = candidate_directory.name
                try:
                    candidate_set = load_candidate_set(
                        study_area_id,
                        candidate_set_id,
                        contract,
                    )
                except (FileNotFoundError, OSError, ValueError):
                    candidate_metadata.append(
                        OptimizationCandidateSetMetadata(
                            candidate_set_id=candidate_set_id,
                            compatible=False,
                            incompatibility_reason="candidate_artifact_unavailable_or_invalid",
                        )
                    )
                    continue

                eligible_count = sum(
                    candidate.eligibility_status == CandidateEligibility.ELIGIBLE
                    for candidate in candidate_set.candidates
                )
                routing_metadata: list[OptimizationRoutingMetadata] = []
                routing_root = processed_directory / "optimization" / "routing-relations"
                if routing_root.is_dir():
                    for routing_directory in sorted(routing_root.iterdir()):
                        if not routing_directory.is_dir() or not ARTIFACT_ID_PATTERN.fullmatch(
                            routing_directory.name
                        ):
                            continue
                        try:
                            manifest = optimization_storage._read_manifest(
                                routing_directory / "manifest.json"
                            )
                        except (FileNotFoundError, OSError, ValueError):
                            continue
                        if manifest.get("candidate_set_id") != candidate_set_id:
                            continue
                        try:
                            routing = _load_routing(
                                study_area_id,
                                routing_directory.name,
                                candidate_set,
                                baseline,
                            )
                            routing_metadata.append(
                                _routing_metadata(
                                    routing_directory.name,
                                    candidate_set,
                                    routing,
                                )
                            )
                        except (FileNotFoundError, OSError, ValueError):
                            routing_metadata.append(
                                OptimizationRoutingMetadata(
                                    routing_relation_id=routing_directory.name,
                                    compatible=False,
                                    incompatibility_reason="routing_artifact_unavailable_or_invalid",
                                    candidate_count=len(candidate_set.candidates),
                                    eligible_candidate_count=eligible_count,
                                )
                            )

                parameters = candidate_set.parameters
                candidate_metadata.append(
                    OptimizationCandidateSetMetadata(
                        candidate_set_id=candidate_set_id,
                        compatible=True,
                        threshold_minutes=parameters.threshold_minutes,
                        minimum_compatible_threshold_seconds=(parameters.threshold_minutes * 60.0),
                        requested_candidate_count=parameters.target_candidate_count,
                        candidate_count=len(candidate_set.candidates),
                        eligible_candidate_count=eligible_count,
                        maximum_snap_distance_m=parameters.maximum_snap_distance_m,
                        minimum_spacing_m=parameters.minimum_spacing_m,
                        metric_crs=parameters.metric_crs,
                        routing_relations=routing_metadata,
                    )
                )

        baseline_metadata.append(
            OptimizationBaselineMetadata(
                baseline_id=contract.baseline_analysis_id,
                compatible=True,
                baseline_label=contract.baseline_label,
                data_classification=contract.data_classification,
                facility_types=list(contract.facility_types),
                selected_mapped_facility_count=contract.selected_mapped_facility_count,
                source_created_at=contract.source_created_at,
                captured_at=contract.captured_at,
                source_road_crs=contract.source_road_crs,
                metric_crs=contract.metric_crs,
                dataset_checksums=contract.dataset_checksums,
                candidate_sets=candidate_metadata,
            )
        )

    return OptimizationInputsResponse(
        study_area=study_area_metadata,
        baselines=baseline_metadata,
    )


@router.get("/inputs", response_model=OptimizationInputsResponse)
def get_optimization_inputs(
    study_area_id: str = Query(..., min_length=1, max_length=120),
    principal: Principal = REQUIRE_PRINCIPAL,
) -> OptimizationInputsResponse:
    """List existing compatible optimization artifacts without running analysis."""

    require_study_area(principal, study_area_id)
    return _discover_inputs(study_area_id)


@router.post(
    "/validate",
    response_model=OptimizationScenarioValidationResponse,
)
def validate_optimization_scenario(
    request: OptimizationScenarioRequest,
    principal: Principal = REQUIRE_PRINCIPAL,
) -> OptimizationScenarioValidationResponse:
    """Validate scenario parameters and artifact compatibility without solving."""

    require_study_area(principal, request.study_area_id)
    try:
        baseline, candidate_set, routing = _load_scenario_artifacts(
            request.study_area_id,
            request.baseline_id,
            request.candidate_set_id,
            request.routing_relation_id,
        )
        optimization_solver._validate_inputs(
            baseline,
            candidate_set,
            routing,
            request.routing_relation_id,
            request.threshold_seconds,
        )
    except FileNotFoundError:
        _http_error(
            404,
            "missing_artifact",
            "The selected baseline, candidate set, or routing relation was not found.",
        )
    except ValueError as error:
        _raise_value_error(error)

    eligible_count = sum(
        candidate.eligibility_status == CandidateEligibility.ELIGIBLE
        for candidate in candidate_set.candidates
    )
    return OptimizationScenarioValidationResponse(
        study_area_id=request.study_area_id,
        baseline_id=request.baseline_id,
        candidate_set_id=request.candidate_set_id,
        routing_relation_id=request.routing_relation_id,
        p=request.p,
        threshold_seconds=request.threshold_seconds,
        candidate_count=len(candidate_set.candidates),
        eligible_candidate_count=eligible_count,
        routing_demand_count=len(candidate_set.routing_demands),
        minimum_compatible_threshold_seconds=(candidate_set.parameters.threshold_minutes * 60.0),
    )


@router.post("/solve", response_model=OptimizationExecutionResponse)
def execute_optimization(
    request: OptimizationScenarioRequest,
    principal: Principal = REQUIRE_PRINCIPAL,
) -> OptimizationExecutionResponse:
    """Execute and persist one MCLP solution on explicit user request."""

    require_study_area(principal, request.study_area_id)
    try:
        solution = optimization_solver.solve_and_store_mclp(
            request.study_area_id,
            request.baseline_id,
            request.candidate_set_id,
            request.routing_relation_id,
            request.p,
            request.threshold_seconds,
        )
    except FileNotFoundError:
        _http_error(
            404,
            "missing_artifact",
            "The selected baseline, candidate set, or routing relation was not found.",
        )
    except ValueError as error:
        _raise_value_error(error)
    except RuntimeError:
        _http_error(500, "solver_failure", "The optimization solver did not complete.")
    except OSError:
        _http_error(500, "persistence_failure", "The solution could not be persisted.")
    return OptimizationExecutionResponse.from_solution(solution)


@router.get("/solutions/{solution_id}", response_model=MCLPSolution)
def get_optimization_solution(
    solution_id: str = PathParameter(pattern=r"^[0-9a-f]{24}$"),
    study_area_id: str = Query(..., min_length=1, max_length=120),
    principal: Principal = REQUIRE_PRINCIPAL,
) -> MCLPSolution:
    """Load a persisted solution and revalidate its source artifact provenance."""

    require_study_area(principal, study_area_id)
    _require_study_area(study_area_id)
    if not _processed_directory(study_area_id).is_dir():
        _http_error(404, "solution_not_found", "The requested solution was not found.")
    try:
        solution = load_mclp_solution(study_area_id, solution_id)
    except FileNotFoundError:
        _http_error(404, "solution_not_found", "The requested solution was not found.")
    except ValueError:
        _http_error(
            409,
            "corrupted_solution",
            "The persisted solution failed its integrity checks.",
        )

    try:
        baseline, candidate_set, routing = _load_scenario_artifacts(
            study_area_id,
            solution.baseline_id,
            solution.candidate_set_id,
            solution.routing_relation_id,
        )
        _, _, input_checksums, _, _ = optimization_solver._validate_inputs(
            baseline,
            candidate_set,
            routing,
            solution.routing_relation_id,
            solution.threshold_seconds,
        )
    except FileNotFoundError:
        _http_error(
            409,
            "source_artifact_missing",
            "A source artifact referenced by the solution is no longer available.",
        )
    except ValueError as error:
        _raise_value_error(error)
    if (
        input_checksums != solution.input_checksums
        or solution.source_dataset_checksums != baseline.contract.dataset_checksums
    ):
        _http_error(
            409,
            "provenance_mismatch",
            "The solution no longer matches its baseline and routing provenance.",
        )
    return solution
