"""Deterministic population-weighted road-node candidate generation."""

import hashlib
import json
import math
from dataclasses import dataclass

import networkx as nx
import numpy as np
from pyproj import CRS, Transformer
from scipy.spatial.distance import cdist
from shapely.geometry import Point

from app.geospatial.network import validate_metric_crs
from app.geospatial.snapping import snap_points
from app.optimization.baseline import BaselineSnapshot
from app.optimization.schemas import (
    CandidateEligibility,
    CandidateGenerationParameters,
    CandidateRecord,
    CandidateRoutingDemand,
    CandidateSupportRecord,
)

CANDIDATE_ALGORITHM_VERSION = "weighted-medoid-v1"
CANDIDATE_SET_SCHEMA_VERSION = 4
MEDOID_DISTANCE_CHUNK_SIZE = 64


@dataclass(frozen=True)
class CandidateGenerationResult:
    candidate_set_id: str
    candidates: tuple[CandidateRecord, ...]
    support: tuple[CandidateSupportRecord, ...]
    routing_demands: tuple[CandidateRoutingDemand, ...]
    candidate_geometries: tuple[Point, ...]
    summary: dict[str, object]
    parameters: CandidateGenerationParameters


@dataclass(frozen=True)
class _Demand:
    cell_id: str
    population: float
    longitude: float
    latitude: float
    metric_x: float
    metric_y: float
    road_node: str
    snapping_distance_m: float


def candidate_set_identity(
    study_area_id: str,
    baseline_analysis_id: str,
    baseline_cells_sha256: str,
    dataset_checksums: dict[str, str],
    parameters: CandidateGenerationParameters,
) -> str:
    identity = {
        "algorithm_version": CANDIDATE_ALGORITHM_VERSION,
        "candidate_set_schema_version": CANDIDATE_SET_SCHEMA_VERSION,
        "baseline_analysis_id": baseline_analysis_id,
        "baseline_cells_sha256": baseline_cells_sha256,
        "dataset_checksums": dataset_checksums,
        "parameters": parameters.model_dump(mode="json"),
        "study_area_id": study_area_id,
    }
    encoded = json.dumps(identity, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()[:24]


def _eligible_demand(
    baseline: BaselineSnapshot,
    threshold_minutes: int,
    metric_crs: CRS,
) -> tuple[
    list[_Demand],
    dict[str, float | int],
    dict[str, dict[str, float | int]],
]:
    cells = baseline.cells
    transformer = Transformer.from_crs("EPSG:4326", metric_crs, always_xy=True)
    demand: list[_Demand] = []
    counts: dict[str, float | int] = {
        "baseline_cell_count": len(cells),
        "eligible_demand_cell_count": 0,
        "eligible_demand_population": 0.0,
        "already_demonstrated_cell_count": 0,
        "already_demonstrated_population": 0.0,
        "unsnapped_cell_count": 0,
        "unsnapped_population": 0.0,
        "observed_zero_population_cell_count": 0,
    }
    unsnapped_by_status: dict[str, dict[str, float | int]] = {}
    threshold_seconds = threshold_minutes * 60.0
    rows = cells.sort_values("cell_id").itertuples()
    for row in rows:
        population = float(row.population)
        if population == 0:
            counts["observed_zero_population_cell_count"] = (
                int(counts["observed_zero_population_cell_count"]) + 1
            )
            continue
        reachability = str(row.reachability_status)
        snapping = str(row.snapping_status)
        travel_time = row.total_travel_time_s
        if snapping != "snapped" or reachability == "unsnapped":
            counts["unsnapped_cell_count"] = int(counts["unsnapped_cell_count"]) + 1
            counts["unsnapped_population"] = (
                float(counts["unsnapped_population"]) + population
            )
            reason = snapping if snapping != "snapped" else reachability
            status_count = unsnapped_by_status.setdefault(
                reason,
                {"cell_count": 0, "population": 0.0},
            )
            status_count["cell_count"] = int(status_count["cell_count"]) + 1
            status_count["population"] = (
                float(status_count["population"]) + population
            )
            continue
        if reachability == "reachable":
            if travel_time is None or not math.isfinite(float(travel_time)):
                raise ValueError(f"Reachable baseline cell {row.cell_id} has no travel time")
            if float(travel_time) <= threshold_seconds:
                counts["already_demonstrated_cell_count"] = (
                    int(counts["already_demonstrated_cell_count"]) + 1
                )
                counts["already_demonstrated_population"] = (
                    float(counts["already_demonstrated_population"]) + population
                )
                continue
        elif reachability != "unreachable":
            raise ValueError(f"Unsupported baseline state for cell {row.cell_id}")
        if not isinstance(row.road_node, str) or not row.road_node.strip():
            raise ValueError(f"Snapped baseline cell {row.cell_id} has no road node")
        distance = row.snapping_distance_m
        if distance is None or not math.isfinite(float(distance)) or float(distance) < 0:
            raise ValueError(f"Snapped baseline cell {row.cell_id} has invalid snap distance")
        longitude = float(row.longitude)
        latitude = float(row.latitude)
        x, y = transformer.transform(longitude, latitude)
        demand.append(
            _Demand(
                cell_id=str(row.cell_id),
                population=population,
                longitude=longitude,
                latitude=latitude,
                metric_x=x,
                metric_y=y,
                road_node=row.road_node,
                snapping_distance_m=float(distance),
            )
        )
    counts["eligible_demand_cell_count"] = len(demand)
    counts["eligible_demand_population"] = sum(item.population for item in demand)
    return demand, counts, unsnapped_by_status


def _farthest_first_seeds(
    coordinates: np.ndarray,
    populations: np.ndarray,
    cell_ids: list[str],
    target_count: int,
) -> list[int]:
    first = min(
        range(len(cell_ids)),
        key=lambda index: (-populations[index], cell_ids[index]),
    )
    selected = [first]
    nearest = np.linalg.norm(coordinates - coordinates[first], axis=1)
    while len(selected) < min(target_count, len(cell_ids)):
        next_index = min(
            (index for index in range(len(cell_ids)) if index not in selected),
            key=lambda index: (
                -populations[index] * nearest[index],
                cell_ids[index],
            ),
        )
        selected.append(next_index)
        nearest = np.minimum(
            nearest,
            np.linalg.norm(coordinates - coordinates[next_index], axis=1),
        )
    return selected


def _assign_to_medoids(
    coordinates: np.ndarray,
    medoids: list[int],
) -> np.ndarray:
    distances = cdist(coordinates, coordinates[medoids], metric="euclidean")
    assignments = np.argmin(distances, axis=1)
    for cluster, medoid_index in enumerate(medoids):
        assignments[medoid_index] = cluster
    return assignments


def _weighted_medoid(
    member_indices: np.ndarray,
    coordinates: np.ndarray,
    populations: np.ndarray,
    cell_ids: list[str],
) -> int:
    member_coordinates = coordinates[member_indices]
    member_weights = populations[member_indices]
    best_index = int(member_indices[0])
    best_cost = math.inf
    for start in range(0, len(member_indices), MEDOID_DISTANCE_CHUNK_SIZE):
        candidates = member_indices[start : start + MEDOID_DISTANCE_CHUNK_SIZE]
        distances = cdist(coordinates[candidates], member_coordinates, metric="euclidean")
        costs = distances @ member_weights
        for offset, candidate_index in enumerate(candidates):
            cost = float(costs[offset])
            if cost < best_cost or (
                math.isclose(cost, best_cost, rel_tol=1e-12, abs_tol=1e-9)
                and cell_ids[int(candidate_index)] < cell_ids[best_index]
            ):
                best_index = int(candidate_index)
                best_cost = cost
    return best_index


def _weighted_k_medoids(
    demand: list[_Demand],
    target_count: int,
    max_iterations: int,
) -> tuple[list[int], np.ndarray, int, bool]:
    coordinates = np.array([(item.metric_x, item.metric_y) for item in demand])
    populations = np.array([item.population for item in demand], dtype=float)
    cell_ids = [item.cell_id for item in demand]
    medoids = _farthest_first_seeds(coordinates, populations, cell_ids, target_count)
    medoids.sort(key=lambda index: cell_ids[index])
    assignments = _assign_to_medoids(coordinates, medoids)
    iterations = 0
    converged = False
    for iteration in range(1, max_iterations + 1):
        iterations = iteration
        updated = [
            _weighted_medoid(
                np.flatnonzero(assignments == cluster),
                coordinates,
                populations,
                cell_ids,
            )
            for cluster in range(len(medoids))
        ]
        updated.sort(key=lambda index: cell_ids[index])
        next_assignments = _assign_to_medoids(coordinates, updated)
        if updated == medoids and np.array_equal(next_assignments, assignments):
            converged = True
            break
        medoids = updated
        assignments = next_assignments
    return medoids, assignments, iterations, converged


def generate_candidates(
    baseline: BaselineSnapshot,
    graph: nx.MultiDiGraph,
    parameters: CandidateGenerationParameters,
) -> CandidateGenerationResult:
    """Generate deterministic candidate medoids from baseline-uncovered demand."""

    if not graph.is_directed() or not isinstance(graph, nx.MultiDiGraph):
        raise ValueError("Candidate generation requires a directed MultiDiGraph")
    metric_crs = validate_metric_crs(parameters.metric_crs)
    if not metric_crs.equals(validate_metric_crs(baseline.contract.metric_crs)):
        raise ValueError("Candidate metric CRS conflicts with the captured baseline")
    if graph.graph.get("crs") != "EPSG:4326":
        raise ValueError("Road graph must be normalized to EPSG:4326 before candidate generation")
    if not graph.number_of_nodes():
        raise ValueError("Candidate generation requires a nonempty road graph")

    demand, counts, unsnapped_by_status = _eligible_demand(
        baseline,
        parameters.threshold_minutes,
        metric_crs,
    )
    summary: dict[str, object] = dict(counts)
    summary["unsnapped_exclusions_by_status"] = unsnapped_by_status
    candidate_set_id = candidate_set_identity(
        baseline.contract.study_area_id,
        baseline.contract.baseline_analysis_id,
        baseline.contract.baseline_cells_sha256,
        baseline.contract.dataset_checksums,
        parameters,
    )
    if not demand:
        raise ValueError("No valid positive-population routable demand remains for candidates")

    medoids, assignments, medoid_iterations, medoid_converged = _weighted_k_medoids(
        demand,
        parameters.target_candidate_count,
        parameters.max_iterations,
    )
    node_transformer = Transformer.from_crs("EPSG:4326", metric_crs, always_xy=True)
    projected_nodes: dict[str, tuple[float, float]] = {}
    node_coordinates: dict[str, tuple[float, float]] = {}
    for node_id, attributes in graph.nodes(data=True):
        if not isinstance(node_id, str):
            raise ValueError("Road graph node identifiers must be stable strings")
        longitude = float(attributes["x"])
        latitude = float(attributes["y"])
        if (
            not math.isfinite(longitude)
            or not math.isfinite(latitude)
            or not -180 <= longitude <= 180
            or not -90 <= latitude <= 90
        ):
            raise ValueError(f"Road node {node_id} has invalid WGS84 coordinates")
        projected = node_transformer.transform(longitude, latitude)
        projected_nodes[str(node_id)] = projected
        node_coordinates[str(node_id)] = (longitude, latitude)

    snapped_records, _ = snap_points(
        [
            (
                demand[index].cell_id,
                demand[index].metric_x,
                demand[index].metric_y,
            )
            for index in medoids
        ],
        projected_nodes,
        parameters.maximum_snap_distance_m,
        "population",
    )
    components: dict[str, str] = {}
    for component in nx.weakly_connected_components(graph):
        component_id = min(str(node_id) for node_id in component)
        for node_id in component:
            components[str(node_id)] = component_id

    candidate_rows: list[CandidateRecord] = []
    candidate_geometries: list[Point] = []
    support_rows: list[CandidateSupportRecord] = []
    for cluster, medoid_index in enumerate(medoids):
        anchor = demand[medoid_index]
        candidate_id = hashlib.sha256(
            f"{candidate_set_id}:{anchor.cell_id}".encode()
        ).hexdigest()[:24]
        snap = snapped_records[cluster]
        node_id = snap.road_node
        site_longitude, site_latitude = (
            node_coordinates[node_id]
            if node_id is not None
            else (anchor.longitude, anchor.latitude)
        )
        group_indices = np.flatnonzero(assignments == cluster)
        group = [demand[int(index)] for index in group_indices]
        support_population = sum(item.population for item in group)
        candidate_rows.append(
            CandidateRecord(
                candidate_id=candidate_id,
                candidate_set_id=candidate_set_id,
                candidate_algorithm_version=CANDIDATE_ALGORITHM_VERSION,
                source_baseline_analysis_id=baseline.contract.baseline_analysis_id,
                anchor_cell_id=anchor.cell_id,
                anchor_longitude=anchor.longitude,
                anchor_latitude=anchor.latitude,
                longitude=site_longitude,
                latitude=site_latitude,
                graph_node_id=node_id,
                graph_node_longitude=(
                    node_coordinates[node_id][0] if node_id is not None else None
                ),
                graph_node_latitude=(
                    node_coordinates[node_id][1] if node_id is not None else None
                ),
                snap_distance_m=snap.snapping_distance_m,
                snapping_status=snap.status,
                support_population=support_population,
                supporting_demand_cell_count=len(group),
                threshold_minutes=parameters.threshold_minutes,
                requested_candidate_count=parameters.target_candidate_count,
                minimum_spacing_m=parameters.minimum_spacing_m,
                maximum_snap_distance_m=parameters.maximum_snap_distance_m,
                max_iterations=parameters.max_iterations,
                metric_crs=metric_crs.to_string(),
                network_component_id=components.get(node_id) if node_id is not None else None,
                eligibility_status=(
                    CandidateEligibility.ELIGIBLE
                    if snap.status == "snapped"
                    else CandidateEligibility.INELIGIBLE
                ),
                ineligibility_reason=None if snap.status == "snapped" else "anchor_not_snapped",
            )
        )
        candidate_geometries.append(Point(site_longitude, site_latitude))
        support_rows.extend(
            CandidateSupportRecord(
                candidate_id=candidate_id,
                demand_cell_id=item.cell_id,
                population=item.population,
            )
            for item in group
        )

    eligible_by_node: dict[str, list[int]] = {}
    for index, candidate in enumerate(candidate_rows):
        if candidate.eligibility_status == CandidateEligibility.ELIGIBLE:
            if candidate.graph_node_id is None:
                raise ValueError("Snapped candidate is missing its graph node")
            eligible_by_node.setdefault(candidate.graph_node_id, []).append(index)
    for indices in eligible_by_node.values():
        winner = min(
            indices,
            key=lambda index: (
                -candidate_rows[index].support_population,
                candidate_rows[index].anchor_cell_id,
            ),
        )
        for index in indices:
            if index != winner:
                candidate_rows[index] = candidate_rows[index].model_copy(
                    update={
                        "eligibility_status": CandidateEligibility.INELIGIBLE,
                        "ineligibility_reason": "duplicate_graph_node",
                        "duplicate_of_candidate_id": candidate_rows[winner].candidate_id,
                    }
                )

    if parameters.minimum_spacing_m is not None:
        eligible_indices = sorted(
            (
                index
                for index, candidate in enumerate(candidate_rows)
                if candidate.eligibility_status == CandidateEligibility.ELIGIBLE
            ),
            key=lambda index: (
                -candidate_rows[index].support_population,
                candidate_rows[index].anchor_cell_id,
            ),
        )
        accepted: list[tuple[int, float, float]] = []
        for index in eligible_indices:
            candidate = candidate_rows[index]
            if candidate.graph_node_id is None:
                raise ValueError("Eligible candidate is missing a graph node")
            x, y = node_transformer.transform(
                candidate.graph_node_longitude,
                candidate.graph_node_latitude,
            )
            if any(
                math.hypot(x - accepted_x, y - accepted_y) < parameters.minimum_spacing_m
                for _, accepted_x, accepted_y in accepted
            ):
                nearest_candidate_index = min(
                    accepted,
                    key=lambda item: math.hypot(x - item[1], y - item[2]),
                )[0]
                candidate_rows[index] = candidate.model_copy(
                    update={
                        "eligibility_status": CandidateEligibility.INELIGIBLE,
                        "ineligibility_reason": "minimum_spacing",
                        "duplicate_of_candidate_id": candidate_rows[
                            nearest_candidate_index
                        ].candidate_id,
                    }
                )
            else:
                accepted.append((index, x, y))

    ineligible_reasons: dict[str, int] = {}
    for candidate in candidate_rows:
        if candidate.ineligibility_reason is not None:
            ineligible_reasons[candidate.ineligibility_reason] = (
                ineligible_reasons.get(candidate.ineligibility_reason, 0) + 1
            )
    summary.update(
        {
            "candidate_set_id": candidate_set_id,
            "candidate_algorithm_version": CANDIDATE_ALGORITHM_VERSION,
            "medoid_iterations": medoid_iterations,
            "medoid_converged": medoid_converged,
            "requested_candidate_count": parameters.target_candidate_count,
            "generated_candidate_count": len(candidate_rows),
            "eligible_candidate_count": sum(
                candidate.eligibility_status == CandidateEligibility.ELIGIBLE
                for candidate in candidate_rows
            ),
            "ineligible_candidate_count": sum(
                candidate.eligibility_status == CandidateEligibility.INELIGIBLE
                for candidate in candidate_rows
            ),
            "ineligible_reason_counts": ineligible_reasons,
            "candidate_sites_are_hypothetical": True,
            "candidate_feasibility_note": (
                "Road-associated hypothetical points only; parking, land access, "
                "ownership, permission, safety, and operational feasibility are unverified."
            ),
        }
    )
    return CandidateGenerationResult(
        candidate_set_id=candidate_set_id,
        candidates=tuple(candidate_rows),
        support=tuple(sorted(support_rows, key=lambda row: (row.candidate_id, row.demand_cell_id))),
        routing_demands=tuple(
            CandidateRoutingDemand(
                demand_cell_id=item.cell_id,
                population=item.population,
                graph_node_id=item.road_node,
                snapping_distance_m=item.snapping_distance_m,
            )
            for item in demand
        ),
        candidate_geometries=tuple(candidate_geometries),
        summary=summary,
        parameters=parameters,
    )
