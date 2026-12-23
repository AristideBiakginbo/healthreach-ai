"""Deterministic maximum-coverage optimization over captured Phase 5A artifacts."""

import hashlib
import json
import math
import platform
import re

import numpy as np
import pandas as pd
import scipy
from pydantic import ValidationError
from pyproj import CRS
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import coo_matrix

import app.optimization.storage as optimization_storage
from app.optimization.baseline import BaselineSnapshot, capture_baseline
from app.optimization.candidates import (
    CandidateGenerationResult,
    candidate_set_identity,
)
from app.optimization.routing import (
    ROUTING_ALGORITHM_VERSION,
    CandidateRoutingResult,
)
from app.optimization.schemas import (
    BaselineContract,
    CandidateEligibility,
    CandidatePairStatus,
    CandidateRecord,
    CandidateRoutingCompletion,
    CandidateRoutingRecord,
    CandidateRoutingStatus,
    MCLPSolution,
    SelectedOptimizationSite,
)
from app.optimization.storage import load_candidate_set, load_routing_result

MCLP_ALGORITHM_VERSION = "binary-mclp-v1"
FEASIBILITY_NOTE = (
    "Candidate points are hypothetical road-associated locations; site access, "
    "permission, safety, capacity, staffing, and operational feasibility are unverified."
)


def _checksum(value: object) -> str:
    encoded = json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _candidate_input_checksum(candidate_set: CandidateGenerationResult) -> str:
    candidates = sorted(
        zip(candidate_set.candidates, candidate_set.candidate_geometries, strict=True),
        key=lambda item: item[0].candidate_id,
    )
    return _checksum(
        {
            "candidate_set_id": candidate_set.candidate_set_id,
            "parameters": candidate_set.parameters.model_dump(mode="json"),
            "candidates": [
                {
                    "record": candidate.model_dump(mode="json"),
                    "geometry_wkb": geometry.wkb_hex,
                }
                for candidate, geometry in candidates
            ],
            "support": [
                item.model_dump(mode="json")
                for item in sorted(
                    candidate_set.support,
                    key=lambda item: (item.candidate_id, item.demand_cell_id),
                )
            ],
            "routing_demands": [
                item.model_dump(mode="json")
                for item in sorted(
                    candidate_set.routing_demands,
                    key=lambda item: item.demand_cell_id,
                )
            ],
        }
    )


def _routing_input_checksum(routing: CandidateRoutingResult) -> str:
    return _checksum(
        {
            "algorithm_version": routing.algorithm_version,
            "connector_speed_mps": routing.connector_speed_mps,
            "demand_cell_ids": list(routing.demand_cell_ids),
            "routed_candidate_ids": list(routing.routed_candidate_ids),
            "relations": [
                item.model_dump(mode="json")
                for item in sorted(
                    routing.relations,
                    key=lambda item: (item.candidate_id, item.demand_cell_id),
                )
            ],
            "completions": [
                item.model_dump(mode="json")
                for item in sorted(routing.completions, key=lambda item: item.candidate_id)
            ],
        }
    )


def solution_identity(
    baseline_id: str,
    candidate_set_id: str,
    routing_relation_id: str,
    p: int,
    threshold_seconds: float,
    input_checksums: dict[str, str],
    scipy_version: str,
) -> str:
    """Return a stable identity for one solver input configuration."""

    identity = {
        "algorithm_version": MCLP_ALGORITHM_VERSION,
        "baseline_id": baseline_id,
        "candidate_set_id": candidate_set_id,
        "routing_relation_id": routing_relation_id,
        "p": p,
        "threshold_seconds": float(threshold_seconds),
        "input_checksums": input_checksums,
        "scipy_version": scipy_version,
    }
    return _checksum(identity)[:24]


def _routing_identity(
    candidate_set_id: str,
    routing: CandidateRoutingResult,
) -> str:
    identity = {
        "algorithm_version": routing.algorithm_version,
        "candidate_set_id": candidate_set_id,
        "connector_speed_mps": routing.connector_speed_mps,
        "demand_cell_ids": list(routing.demand_cell_ids),
        "routed_candidate_ids": list(routing.routed_candidate_ids),
    }
    return _checksum(identity)[:24]


def _validate_baseline_cells(
    baseline: BaselineSnapshot,
    threshold_seconds: float,
) -> tuple[dict[str, tuple[float, str, float | None, str | None]], float, float]:
    cells = baseline.cells
    required = {"cell_id", "population", "reachability_status", "total_travel_time_s"}
    if not required <= set(cells.columns):
        raise ValueError("Baseline cells are missing required population or routing fields")
    if not cells.empty and (
        cells.crs is None or not CRS.from_user_input(cells.crs).equals("EPSG:4326")
    ):
        raise ValueError("Baseline cells must use EPSG:4326")
    if (
        cells["cell_id"].isna().any()
        or cells["cell_id"].astype(str).str.strip().eq("").any()
        or cells["cell_id"].astype(str).duplicated().any()
    ):
        raise ValueError("Baseline cell identifiers must be present and unique")

    has_snapping_status = "snapping_status" in cells.columns
    cell_data: dict[str, tuple[float, str, float | None, str | None]] = {}
    populations: list[float] = []
    baseline_covered: list[float] = []
    for row in cells.sort_values("cell_id").itertuples(index=False):
        cell_id = str(row.cell_id)
        population = float(row.population)
        status = str(row.reachability_status)
        travel_time_value = row.total_travel_time_s
        travel_time = None if pd.isna(travel_time_value) else float(travel_time_value)
        snapping_status = str(row.snapping_status) if has_snapping_status else None
        if not math.isfinite(population) or population < 0:
            raise ValueError(f"Baseline cell {cell_id} has invalid modeled population")
        if status not in {"reachable", "unreachable", "unsnapped"}:
            raise ValueError(f"Baseline cell {cell_id} has unsupported reachability status")
        if status == "reachable":
            if travel_time is None or not math.isfinite(travel_time) or travel_time < 0:
                raise ValueError(f"Reachable baseline cell {cell_id} has invalid travel time")
            if travel_time <= threshold_seconds:
                baseline_covered.append(population)
        elif travel_time is not None:
            raise ValueError(f"Non-reachable baseline cell {cell_id} has a travel time")
        cell_data[cell_id] = (population, status, travel_time, snapping_status)
        populations.append(population)

    return cell_data, math.fsum(populations), math.fsum(baseline_covered)


def _validate_inputs(
    baseline: BaselineSnapshot,
    candidate_set: CandidateGenerationResult,
    routing: CandidateRoutingResult,
    routing_relation_id: str,
    threshold_seconds: float,
) -> tuple[
    dict[str, tuple[float, str, float | None, str | None]],
    dict[str, CandidateRecord],
    dict[str, str],
    float,
    float,
]:
    contract = baseline.contract
    if re.fullmatch(r"[0-9a-f]{24}", routing_relation_id) is None:
        raise ValueError("routing_relation_id has an invalid format")
    if not math.isfinite(threshold_seconds) or threshold_seconds < 0:
        raise ValueError("threshold_seconds must be a nonnegative finite value")
    generation_threshold_seconds = candidate_set.parameters.threshold_minutes * 60.0
    if threshold_seconds < generation_threshold_seconds:
        raise ValueError(
            "threshold_seconds cannot be lower than the candidate-set generation "
            "threshold; excluded baseline demand would be missing from the routing universe"
        )
    if candidate_set.candidate_set_id != candidate_set_identity(
        contract.study_area_id,
        contract.baseline_analysis_id,
        contract.baseline_cells_sha256,
        contract.dataset_checksums,
        candidate_set.parameters,
    ):
        raise ValueError("Candidate set identity does not match the selected baseline")
    if not CRS.from_user_input(candidate_set.parameters.metric_crs).equals(
        CRS.from_user_input(contract.metric_crs)
    ):
        raise ValueError("Candidate set metric CRS does not match the selected baseline")
    if any(
        candidate.candidate_set_id != candidate_set.candidate_set_id
        or candidate.source_baseline_analysis_id != contract.baseline_analysis_id
        for candidate in candidate_set.candidates
    ):
        raise ValueError("Candidate records do not match the selected baseline and set")
    candidate_ids = [item.candidate_id for item in candidate_set.candidates]
    if len(set(candidate_ids)) != len(candidate_ids):
        raise ValueError("Candidate IDs must be unique")
    if len(candidate_set.candidates) != len(candidate_set.candidate_geometries):
        raise ValueError("Candidate points do not match candidate records")
    for candidate, geometry in zip(
        candidate_set.candidates,
        candidate_set.candidate_geometries,
        strict=True,
    ):
        if (
            geometry.is_empty
            or geometry.geom_type != "Point"
            or geometry.x != candidate.longitude
            or geometry.y != candidate.latitude
        ):
            raise ValueError("Candidate point geometry conflicts with its coordinates")

    cells, baseline_population, baseline_covered = _validate_baseline_cells(
        baseline,
        threshold_seconds,
    )
    demands = {item.demand_cell_id: item for item in candidate_set.routing_demands}
    if len(demands) != len(candidate_set.routing_demands):
        raise ValueError("Candidate routing demand IDs must be unique")
    for demand_id, demand in demands.items():
        baseline_cell = cells.get(demand_id)
        if baseline_cell is None:
            raise ValueError(f"Routing demand {demand_id} is absent from the baseline")
        population, status, travel_time, snapping_status = baseline_cell
        if demand.population != population or demand.population <= 0:
            raise ValueError(f"Routing demand {demand_id} population conflicts with baseline")
        if (
            status == "reachable"
            and travel_time is not None
            and (travel_time <= generation_threshold_seconds)
        ):
            raise ValueError(
                f"Routing demand {demand_id} was already covered at candidate generation threshold"
            )
        if snapping_status is not None and snapping_status != "snapped":
            raise ValueError(f"Routing demand {demand_id} is not snapped")

    if routing.algorithm_version != ROUTING_ALGORITHM_VERSION:
        raise ValueError("Routing algorithm version is unsupported")
    connector_speed_value = contract.analysis_parameters.get("connector_speed_mps")
    if (
        not isinstance(connector_speed_value, (int, float))
        or not math.isfinite(float(connector_speed_value))
        or float(connector_speed_value) <= 0
        or routing.connector_speed_mps != float(connector_speed_value)
    ):
        raise ValueError("Routing connector speed conflicts with the selected baseline")
    if routing_relation_id != _routing_identity(candidate_set.candidate_set_id, routing):
        raise ValueError("Routing relation ID does not match the provided routing result")
    if len(set(routing.demand_cell_ids)) != len(routing.demand_cell_ids) or (
        set(routing.demand_cell_ids) != set(demands)
    ):
        raise ValueError("Routing demand universe conflicts with the candidate set")
    if tuple(sorted(routing.demand_cell_ids)) != routing.demand_cell_ids:
        raise ValueError("Routing demand IDs must use their canonical sorted order")
    if len(set(routing.routed_candidate_ids)) != len(routing.routed_candidate_ids):
        raise ValueError("Routing result contains duplicate completed candidate IDs")

    candidate_by_id = {item.candidate_id: item for item in candidate_set.candidates}
    completions = {item.candidate_id: item for item in routing.completions}
    if len(completions) != len(routing.completions) or set(completions) != set(candidate_by_id):
        raise ValueError("Routing completion records do not match the candidate set")
    if set(routing.routed_candidate_ids) != {
        item.candidate_id
        for item in routing.completions
        if item.status == CandidateRoutingStatus.COMPLETE
    }:
        raise ValueError("Routed candidate IDs do not match completed routing records")
    if tuple(sorted(routing.routed_candidate_ids)) != routing.routed_candidate_ids:
        raise ValueError("Routed candidate IDs must use their canonical sorted order")
    relation_keys: set[tuple[str, str]] = set()
    relation_counts: dict[str, int] = {}
    for relation in routing.relations:
        key = (relation.candidate_id, relation.demand_cell_id)
        if key in relation_keys:
            raise ValueError("Routing relation contains duplicate candidate-demand pairs")
        relation_keys.add(key)
        relation_counts[relation.candidate_id] = relation_counts.get(relation.candidate_id, 0) + 1
        if (
            relation.candidate_id not in candidate_by_id
            or relation.demand_cell_id not in demands
            or relation.reachability_status != CandidatePairStatus.REACHABLE
            or candidate_by_id[relation.candidate_id].eligibility_status
            != CandidateEligibility.ELIGIBLE
        ):
            raise ValueError("Routing relation contains an invalid candidate-demand pair")
        if not math.isfinite(relation.total_travel_time_s) or relation.total_travel_time_s < 0:
            raise ValueError("Routing relation contains an invalid travel time")
        candidate = candidate_by_id[relation.candidate_id]
        demand = demands[relation.demand_cell_id]
        if candidate.snap_distance_m is None or not math.isclose(
            relation.candidate_connector_travel_time_s,
            candidate.snap_distance_m / routing.connector_speed_mps,
            rel_tol=1e-12,
            abs_tol=1e-9,
        ):
            raise ValueError("Routing candidate connector conflicts with its snap distance")
        if not math.isclose(
            relation.demand_connector_travel_time_s,
            demand.snapping_distance_m / routing.connector_speed_mps,
            rel_tol=1e-12,
            abs_tol=1e-9,
        ):
            raise ValueError("Routing demand connector conflicts with its snap distance")
        if not math.isclose(
            relation.total_travel_time_s,
            relation.network_travel_time_s
            + relation.candidate_connector_travel_time_s
            + relation.demand_connector_travel_time_s,
            rel_tol=1e-12,
            abs_tol=1e-9,
        ):
            raise ValueError("Routing total time does not reconcile with its components")
    for candidate_id, candidate in candidate_by_id.items():
        completion = completions[candidate_id]
        if completion.demand_cell_count != len(demands):
            raise ValueError("Routing completion demand count conflicts with its demand universe")
        if candidate.eligibility_status == CandidateEligibility.ELIGIBLE:
            if completion.status != CandidateRoutingStatus.COMPLETE:
                raise ValueError(
                    "Every eligible candidate must have complete routing before optimization"
                )
            if completion.reachable_pair_count != relation_counts.get(
                candidate_id, 0
            ) or completion.unreachable_pair_count != len(demands) - relation_counts.get(
                candidate_id, 0
            ):
                raise ValueError("Completed routing counts do not reconcile with sparse pairs")
        elif (
            completion.status != CandidateRoutingStatus.INELIGIBLE
            or relation_counts.get(candidate_id, 0) != 0
        ):
            raise ValueError("Ineligible candidate has inconsistent routing completion")

    checksums = {
        "baseline_cells_sha256": contract.baseline_cells_sha256,
        "candidate_set_sha256": _candidate_input_checksum(candidate_set),
        "routing_relation_sha256": _routing_input_checksum(routing),
    }
    return cells, candidate_by_id, checksums, baseline_population, baseline_covered


def solve_mclp(
    baseline: BaselineSnapshot,
    candidate_set: CandidateGenerationResult,
    routing: CandidateRoutingResult,
    routing_relation_id: str,
    p: int,
    threshold_seconds: float,
) -> MCLPSolution:
    """Solve an at-most-p binary MCLP problem from validated Phase 5A artifacts."""

    if isinstance(p, bool) or not isinstance(p, int) or p <= 0:
        raise ValueError("p must be a positive integer")
    (
        cell_data,
        candidates_by_id,
        input_checksums,
        baseline_population,
        baseline_covered,
    ) = _validate_inputs(
        baseline,
        candidate_set,
        routing,
        routing_relation_id,
        threshold_seconds,
    )
    demand_by_id = {item.demand_cell_id: item for item in candidate_set.routing_demands}
    newly_eligible = {}
    for demand_id, demand in demand_by_id.items():
        _, baseline_status, baseline_time, _ = cell_data[demand_id]
        if (
            baseline_status != "reachable"
            or baseline_time is None
            or baseline_time > threshold_seconds
        ):
            newly_eligible[demand_id] = demand
    demand_ids = sorted(newly_eligible)
    demand_indices = {demand_id: index for index, demand_id in enumerate(demand_ids)}
    candidate_reachability: dict[str, set[str]] = {
        candidate_id: set()
        for candidate_id, candidate in candidates_by_id.items()
        if candidate.eligibility_status == CandidateEligibility.ELIGIBLE
    }
    for relation in routing.relations:
        if relation.total_travel_time_s <= threshold_seconds:
            if relation.demand_cell_id in newly_eligible:
                candidate_reachability[relation.candidate_id].add(relation.demand_cell_id)

    active_candidate_ids = sorted(
        candidate_id for candidate_id, reached in candidate_reachability.items() if reached
    )
    modeled_population = baseline_population

    def coverage_percent(population: float) -> float:
        if modeled_population == 0:
            return 0.0
        return min(100.0, max(0.0, population * 100.0 / modeled_population))

    selected_ids: list[str] = []
    solver_message = "No candidate can reach newly uncovered demand at this threshold."
    solver_status_code = 0
    if active_candidate_ids and demand_ids:
        x_count = len(active_candidate_ids)
        y_count = len(demand_ids)
        row_indices: list[int] = [0] * x_count
        column_indices: list[int] = list(range(x_count))
        coefficients: list[float] = [1.0] * x_count
        candidate_columns = {
            candidate_id: index for index, candidate_id in enumerate(active_candidate_ids)
        }
        demand_candidates: dict[str, list[str]] = {demand_id: [] for demand_id in demand_ids}
        for candidate_id, reached in candidate_reachability.items():
            for demand_id in reached:
                demand_candidates[demand_id].append(candidate_id)
        for demand_id, demand_index in demand_indices.items():
            row_index = demand_index + 1
            row_indices.append(row_index)
            column_indices.append(x_count + demand_index)
            coefficients.append(1.0)
            for candidate_id in demand_candidates[demand_id]:
                row_indices.append(row_index)
                column_indices.append(candidate_columns[candidate_id])
                coefficients.append(-1.0)

        matrix = coo_matrix(
            (coefficients, (row_indices, column_indices)),
            shape=(y_count + 1, x_count + y_count),
        ).tocsr()
        objective = np.zeros(x_count + y_count, dtype=float)
        for demand_id, demand_index in demand_indices.items():
            objective[x_count + demand_index] = -newly_eligible[demand_id].population
        constraints = LinearConstraint(
            matrix,
            lb=np.full(y_count + 1, -np.inf),
            ub=np.array([min(p, x_count), *([0.0] * y_count)]),
        )
        result = milp(
            c=objective,
            integrality=np.ones(x_count + y_count, dtype=np.int8),
            bounds=Bounds(
                np.zeros(x_count + y_count),
                np.ones(x_count + y_count),
            ),
            constraints=constraints,
            options={"mip_rel_gap": 0.0, "presolve": True},
        )
        if not result.success or result.x is None:
            raise RuntimeError(f"MCLP solver did not find an optimum: {result.message}")
        solver_message = str(result.message)
        solver_status_code = int(result.status)
        selected_ids = [
            candidate_id
            for index, candidate_id in enumerate(active_candidate_ids)
            if result.x[index] > 0.5
        ]

        covered = set().union(*(candidate_reachability[item] for item in selected_ids))
        for candidate_id in sorted(selected_ids, reverse=True):
            remaining = (
                set().union(
                    *(candidate_reachability[item] for item in selected_ids if item != candidate_id)
                )
                if len(selected_ids) > 1
                else set()
            )
            if remaining == covered:
                selected_ids.remove(candidate_id)
        solver_objective = math.fsum(newly_eligible[item].population for item in covered)
        if not math.isclose(
            solver_objective,
            -float(result.fun),
            rel_tol=1e-9,
            abs_tol=1e-8,
        ):
            raise RuntimeError("MCLP solution objective does not reconcile with selected sites")
    else:
        solver_objective = 0.0

    covered_demand_ids = (
        set().union(*(candidate_reachability[item] for item in selected_ids))
        if selected_ids
        else set()
    )
    newly_covered = math.fsum(
        newly_eligible[item].population for item in sorted(covered_demand_ids)
    )
    total_covered = baseline_covered + newly_covered
    if total_covered > modeled_population and not math.isclose(
        total_covered,
        modeled_population,
        rel_tol=1e-12,
        abs_tol=1e-8,
    ):
        raise ValueError("Baseline and newly covered populations exceed modeled population")
    baseline_percent = coverage_percent(baseline_covered)
    newly_covered_percent = coverage_percent(newly_covered)
    total_percent = coverage_percent(total_covered)
    coverage_gain_relative = (
        newly_covered * 100.0 / baseline_covered if baseline_covered > 0 else None
    )
    identity = solution_identity(
        baseline.contract.baseline_analysis_id,
        candidate_set.candidate_set_id,
        routing_relation_id,
        p,
        threshold_seconds,
        input_checksums,
        scipy.__version__,
    )
    selected_sites = tuple(
        SelectedOptimizationSite(
            candidate_id=candidate_id,
            longitude=candidates_by_id[candidate_id].longitude,
            latitude=candidates_by_id[candidate_id].latitude,
        )
        for candidate_id in sorted(selected_ids)
    )
    return MCLPSolution(
        solution_id=identity,
        baseline_id=baseline.contract.baseline_analysis_id,
        candidate_set_id=candidate_set.candidate_set_id,
        routing_relation_id=routing_relation_id,
        p=p,
        selected_site_count=len(selected_ids),
        selected_candidate_ids=tuple(sorted(selected_ids)),
        selected_sites=selected_sites,
        threshold_seconds=threshold_seconds,
        solver_status="optimal",
        solver_status_code=solver_status_code,
        solver_status_message=solver_message,
        objective_value=newly_covered,
        baseline_modeled_population=modeled_population,
        baseline_covered_population=baseline_covered,
        newly_covered_population=newly_covered,
        total_covered_population_after_optimization=total_covered,
        baseline_coverage_percent_of_modeled_population=baseline_percent,
        newly_covered_percent_of_modeled_population=newly_covered_percent,
        total_coverage_percent_of_modeled_population=total_percent,
        coverage_gain_percentage_points=max(0.0, total_percent - baseline_percent),
        coverage_gain_percent_of_baseline_covered_population=coverage_gain_relative,
        scipy_version=scipy.__version__,
        python_version=platform.python_version(),
        algorithm_version=MCLP_ALGORITHM_VERSION,
        input_checksums=input_checksums,
        source_dataset_checksums=baseline.contract.dataset_checksums,
        feasibility_note=FEASIBILITY_NOTE,
    )


def solve_and_store_mclp(
    study_area_id: str,
    baseline_id: str,
    candidate_set_id: str,
    routing_relation_id: str,
    p: int,
    threshold_seconds: float,
) -> MCLPSolution:
    """Load existing artifacts, solve, and persist without capturing or replacing inputs."""

    from app.data_engineering.storage import study_area_directory
    from app.optimization.solution_storage import store_mclp_solution

    if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,119}", baseline_id) is None:
        raise ValueError("baseline_id has an invalid format")
    if re.fullmatch(r"[0-9a-f]{24}", routing_relation_id) is None:
        raise ValueError("routing_relation_id has an invalid format")
    baseline_directory = (
        study_area_directory(study_area_id) / "optimization" / "baselines" / baseline_id
    )
    if not baseline_directory.is_dir():
        raise FileNotFoundError("The selected persisted baseline snapshot does not exist")
    baseline = capture_baseline(study_area_id, baseline_id)
    candidate_set = load_candidate_set(
        study_area_id,
        candidate_set_id,
        baseline.contract,
    )
    try:
        routing = load_routing_result(
            study_area_id,
            routing_relation_id,
            candidate_set,
            baseline.contract,
        )
    except ValueError:
        route_directory = (
            optimization_storage.optimization_directory(study_area_id)
            / "routing-relations"
            / routing_relation_id
        )
        manifest = optimization_storage._read_manifest(route_directory / "manifest.json")
        if manifest.get("artifact_version") != 1:
            raise
        routing = _load_legacy_v1_routing(
            study_area_id,
            routing_relation_id,
            candidate_set,
            baseline.contract,
            manifest,
        )
    result = solve_mclp(
        baseline,
        candidate_set,
        routing,
        routing_relation_id,
        p,
        threshold_seconds,
    )
    store_mclp_solution(study_area_id, result)
    return result


def _load_legacy_v1_routing(
    study_area_id: str,
    routing_relation_id: str,
    candidate_set: CandidateGenerationResult,
    expected_baseline: BaselineContract,
    manifest: dict[str, object],
) -> CandidateRoutingResult:
    """Validate persisted v1 routes without weakening Phase 5A's v2 loader."""

    baseline = expected_baseline
    expected_candidate_id = candidate_set_identity(
        baseline.study_area_id,
        baseline.baseline_analysis_id,
        baseline.baseline_cells_sha256,
        baseline.dataset_checksums,
        candidate_set.parameters,
    )
    expected_fields = {
        "artifact_type": "candidate_routing_relation",
        "artifact_version": 1,
        "routing_id": routing_relation_id,
        "study_area_id": study_area_id,
        "baseline_analysis_id": baseline.baseline_analysis_id,
        "baseline_contract": baseline.model_dump(mode="json"),
        "dataset_checksums": baseline.dataset_checksums,
        "baseline_cells_sha256": baseline.baseline_cells_sha256,
        "candidate_set_id": expected_candidate_id,
        "source_road_crs": baseline.source_road_crs,
        "metric_crs": baseline.metric_crs,
        "normalized_graph_crs": "EPSG:4326",
        "routing_algorithm_version": ROUTING_ALGORITHM_VERSION,
        "software_model_version": ROUTING_ALGORITHM_VERSION,
        "directionality": (
            "Demand-to-candidate travel semantics; Dijkstra starts at candidate "
            "nodes in the reversed directed road graph."
        ),
        "parallel_edge_handling": (
            "NetworkX weighted MultiDiGraph routing selects the minimum travel-time "
            "edge for each parallel transition."
        ),
        "edge_weight": "travel_time_s",
        "edge_time_formula": "3.6 * length_m / speed_kmh",
        "connector_time_handling": (
            "Candidate and demand snap distances are each divided by the recorded "
            "connector speed and added to network travel time."
        ),
        "sparse_relation": True,
    }
    if any(manifest.get(key) != value for key, value in expected_fields.items()):
        raise ValueError("Legacy routing artifact provenance is inconsistent")
    connector_speed = optimization_storage._baseline_connector_speed(baseline)
    if manifest.get("connector_speed_mps") != connector_speed:
        raise ValueError("Legacy routing connector speed conflicts with the baseline")

    route_directory = (
        optimization_storage.optimization_directory(study_area_id)
        / "routing-relations"
        / routing_relation_id
    )
    optimization_storage._validate_artifact_files(
        route_directory,
        manifest,
        optimization_storage.ROUTING_FILE_NAMES,
    )
    try:
        relations_frame = pd.read_parquet(
            route_directory / optimization_storage.ROUTING_FILE_NAMES["relations"]
        )
        completion_frame = pd.read_parquet(
            route_directory / optimization_storage.ROUTING_FILE_NAMES["candidate_status"]
        )
        relations = tuple(
            CandidateRoutingRecord.model_validate(row)
            for row in relations_frame.to_dict(orient="records")
        )
        completions = tuple(
            CandidateRoutingCompletion.model_validate(row)
            for row in completion_frame.to_dict(orient="records")
        )
    except (OSError, ValueError, ValidationError) as error:
        raise ValueError("Legacy routing artifact contains unreadable or invalid tables") from error

    demand_ids_value = manifest.get("demand_cell_ids")
    routed_ids_value = manifest.get("routed_candidate_ids")
    if (
        not isinstance(demand_ids_value, list)
        or not all(isinstance(item, str) for item in demand_ids_value)
        or not isinstance(routed_ids_value, list)
        or not all(isinstance(item, str) for item in routed_ids_value)
    ):
        raise ValueError("Legacy routing artifact identifiers are invalid")
    routing = CandidateRoutingResult(
        relations=relations,
        completions=completions,
        routed_candidate_ids=tuple(routed_ids_value),
        demand_cell_ids=tuple(demand_ids_value),
        connector_speed_mps=connector_speed,
        algorithm_version=ROUTING_ALGORITHM_VERSION,
    )
    optimization_storage._validate_routing_result(baseline, candidate_set, routing)
    expected_counts = {
        "candidate_count": len(candidate_set.candidates),
        "demand_cell_count": len(routing.demand_cell_ids),
        "demand_cell_ids": list(routing.demand_cell_ids),
        "reachable_relation_count": len(routing.relations),
        "complete_candidate_count": sum(
            item.status == CandidateRoutingStatus.COMPLETE for item in routing.completions
        ),
        "uncomputed_candidate_count": sum(
            item.status == CandidateRoutingStatus.UNCOMPUTED for item in routing.completions
        ),
        "routed_candidate_ids": list(routing.routed_candidate_ids),
    }
    if any(manifest.get(key) != value for key, value in expected_counts.items()):
        raise ValueError("Legacy routing artifact counts do not reconcile")
    if optimization_storage._routing_identity(candidate_set, routing) != routing_relation_id:
        raise ValueError("Legacy routing artifact deterministic identity does not reconcile")
    return routing
