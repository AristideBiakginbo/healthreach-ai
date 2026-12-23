"""Sparse, directed candidate-to-demand travel-time routing."""

import math
from collections.abc import Collection
from dataclasses import dataclass

import networkx as nx

from app.optimization.candidates import CandidateGenerationResult
from app.optimization.schemas import (
    CandidateEligibility,
    CandidatePairStatus,
    CandidateRecord,
    CandidateRoutingCompletion,
    CandidateRoutingDemand,
    CandidateRoutingRecord,
    CandidateRoutingStatus,
)

ROUTING_ALGORITHM_VERSION = "directed-demand-to-site-v1"
# Routing-time comparisons allow sub-nanosecond absolute noise or 1e-12 relative error.
ROUTING_TIME_REL_TOLERANCE = 1e-12
ROUTING_TIME_ABS_TOLERANCE_S = 1e-9
VALID_DEMAND_SNAPPING_STATES = {
    "snapped",
    "beyond_maximum",
    "invalid",
    "no_node",
}


@dataclass(frozen=True)
class CandidateRoutingResult:
    relations: tuple[CandidateRoutingRecord, ...]
    completions: tuple[CandidateRoutingCompletion, ...]
    routed_candidate_ids: tuple[str, ...]
    demand_cell_ids: tuple[str, ...]
    connector_speed_mps: float
    algorithm_version: str = ROUTING_ALGORITHM_VERSION


def route_candidates(
    graph: nx.MultiDiGraph,
    candidates: tuple[CandidateRecord, ...],
    demands: tuple[CandidateRoutingDemand, ...],
    connector_speed_mps: float,
    candidate_ids: Collection[str] | None = None,
) -> CandidateRoutingResult:
    """Route eligible candidates in reverse graph direction to preserve demand→site travel."""

    if not graph.is_directed() or not isinstance(graph, nx.MultiDiGraph):
        raise ValueError("Candidate routing requires a directed MultiDiGraph")
    if graph.graph.get("crs") != "EPSG:4326":
        raise ValueError("Road graph must be normalized to EPSG:4326 before routing")
    if not math.isfinite(connector_speed_mps) or connector_speed_mps <= 0:
        raise ValueError("Connector speed must be a positive finite value")
    for source, target, key, attributes in graph.edges(keys=True, data=True):
        weight = attributes.get("travel_time_s")
        if (
            not isinstance(weight, (int, float))
            or not math.isfinite(float(weight))
            or float(weight) < 0
        ):
            raise ValueError(
                f"Road edge {source}->{target} key {key} has invalid travel-time weight"
            )
    candidate_by_id = {candidate.candidate_id: candidate for candidate in candidates}
    if len(candidate_by_id) != len(candidates):
        raise ValueError("Candidate IDs must be unique")
    demand_by_id = {demand.demand_cell_id: demand for demand in demands}
    if len(demand_by_id) != len(demands):
        raise ValueError("Demand-cell IDs must be unique")
    selected_ids = (
        set(candidate_by_id)
        if candidate_ids is None
        else set(candidate_ids)
    )
    if not selected_ids <= set(candidate_by_id):
        raise ValueError("Requested routing candidate ID is not in this candidate set")
    if candidate_ids is not None and len(selected_ids) != len(candidate_ids):
        raise ValueError("Requested routing candidate IDs must be unique")
    if any(demand.graph_node_id not in graph for demand in demands):
        raise ValueError("Routable demand references a road node missing from the graph")

    reverse = graph.reverse(copy=False)
    relations: list[CandidateRoutingRecord] = []
    completions: list[CandidateRoutingCompletion] = []
    routed_ids: list[str] = []
    for candidate in sorted(candidates, key=lambda item: item.candidate_id):
        if candidate.eligibility_status != CandidateEligibility.ELIGIBLE:
            completions.append(
                CandidateRoutingCompletion(
                    candidate_id=candidate.candidate_id,
                    status=CandidateRoutingStatus.INELIGIBLE,
                    demand_cell_count=len(demands),
                    reachable_pair_count=0,
                    unreachable_pair_count=0,
                )
            )
            continue
        if candidate.candidate_id not in selected_ids:
            completions.append(
                CandidateRoutingCompletion(
                    candidate_id=candidate.candidate_id,
                    status=CandidateRoutingStatus.UNCOMPUTED,
                    demand_cell_count=len(demands),
                    reachable_pair_count=0,
                    unreachable_pair_count=0,
                )
            )
            continue
        if candidate.graph_node_id is None or candidate.graph_node_id not in reverse:
            raise ValueError(
                f"Eligible candidate {candidate.candidate_id} has no valid graph node"
            )
        if candidate.snap_distance_m is None:
            raise ValueError(
                f"Eligible candidate {candidate.candidate_id} has no connector distance"
            )
        distances = nx.single_source_dijkstra_path_length(
            reverse,
            candidate.graph_node_id,
            weight="travel_time_s",
        )
        candidate_connector_s = candidate.snap_distance_m / connector_speed_mps
        reachable_count = 0
        for demand in demands:
            network_time = distances.get(demand.graph_node_id)
            if network_time is None:
                continue
            demand_connector_s = demand.snapping_distance_m / connector_speed_mps
            relations.append(
                CandidateRoutingRecord(
                    candidate_id=candidate.candidate_id,
                    demand_cell_id=demand.demand_cell_id,
                    network_travel_time_s=float(network_time),
                    candidate_connector_travel_time_s=candidate_connector_s,
                    demand_connector_travel_time_s=demand_connector_s,
                    total_travel_time_s=(
                        float(network_time)
                        + candidate_connector_s
                        + demand_connector_s
                    ),
                    reachability_status=CandidatePairStatus.REACHABLE,
                )
            )
            reachable_count += 1
        completions.append(
            CandidateRoutingCompletion(
                candidate_id=candidate.candidate_id,
                status=CandidateRoutingStatus.COMPLETE,
                demand_cell_count=len(demands),
                reachable_pair_count=reachable_count,
                unreachable_pair_count=len(demands) - reachable_count,
            )
        )
        routed_ids.append(candidate.candidate_id)

    return CandidateRoutingResult(
        relations=tuple(
            sorted(relations, key=lambda item: (item.candidate_id, item.demand_cell_id))
        ),
        completions=tuple(completions),
        routed_candidate_ids=tuple(sorted(routed_ids)),
        demand_cell_ids=tuple(sorted(demand_by_id)),
        connector_speed_mps=connector_speed_mps,
    )


def classify_pair_status(
    candidate_id: str,
    demand_cell_id: str,
    routing: CandidateRoutingResult,
    demand_snapping_status: str,
    candidate_eligibility: CandidateEligibility,
) -> CandidatePairStatus:
    """Distinguish absent sparse records by completion and demand snapping state."""

    if demand_snapping_status != "snapped":
        if demand_snapping_status not in VALID_DEMAND_SNAPPING_STATES:
            raise ValueError("Demand snapping status is unsupported")
        return CandidatePairStatus.UNSNAPPED
    if candidate_eligibility != CandidateEligibility.ELIGIBLE:
        return CandidatePairStatus.CANDIDATE_INELIGIBLE
    if demand_cell_id not in routing.demand_cell_ids:
        raise ValueError("Demand cell is outside this routing relation's demand universe")
    completion = next(
        (
            item
            for item in routing.completions
            if item.candidate_id == candidate_id
        ),
        None,
    )
    if completion is None:
        raise ValueError("Candidate is outside this routing result")
    if completion.status == CandidateRoutingStatus.UNCOMPUTED:
        return CandidatePairStatus.UNCOMPUTED
    if completion.status == CandidateRoutingStatus.INELIGIBLE:
        return CandidatePairStatus.CANDIDATE_INELIGIBLE
    if any(
        relation.candidate_id == candidate_id
        and relation.demand_cell_id == demand_cell_id
        for relation in routing.relations
    ):
        return CandidatePairStatus.REACHABLE
    return CandidatePairStatus.UNREACHABLE


def route_candidate_set(
    graph: nx.MultiDiGraph,
    candidate_set: CandidateGenerationResult,
    connector_speed_mps: float,
    candidate_ids: Collection[str] | None = None,
) -> CandidateRoutingResult:
    """Route a generated candidate set against its eligible baseline demand universe."""

    return route_candidates(
        graph=graph,
        candidates=candidate_set.candidates,
        demands=candidate_set.routing_demands,
        connector_speed_mps=connector_speed_mps,
        candidate_ids=candidate_ids,
    )
