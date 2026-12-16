"""Multi-source Dijkstra and coverage metrics."""

import networkx as nx
import numpy as np

from app.geospatial.schemas import (
    AccessibilityResult,
    CoverageSummary,
    ReachabilityStatus,
)


def compute_accessibility(
    graph: nx.MultiDiGraph,
    population_nodes: dict[str, str],
    facility_nodes: dict[str, str],
    populations: dict[str, float],
    snapping_distances_m: dict[str, float],
    facility_snapping_distances_m: dict[str, float],
    facility_connector_speed_mps: float = 1.4,
) -> list[AccessibilityResult]:
    if facility_nodes:
        reverse = graph.reverse(copy=False)
        super_source = "__healthreach_virtual_source__"
        augmented = nx.MultiDiGraph()
        augmented.add_nodes_from(reverse.nodes(data=True))
        for source, target, key, data in reverse.edges(keys=True, data=True):
            augmented.add_edge(
                str(source),
                str(target),
                key=key,
                **data.copy(),
            )
        augmented.add_node(super_source)
        node_to_facility: dict[str, str] = {}
        for facility_id, node_id in facility_nodes.items():
            if node_id not in augmented:
                continue
            connector_m = facility_snapping_distances_m.get(facility_id, 0.0)
            connector_s = connector_m / facility_connector_speed_mps
            augmented.add_edge(
                super_source,
                node_id,
                key=0,
                travel_time_s=connector_s,
                length_m=connector_m,
                road_type="facility_connector",
                speed_source="estimated",
            )
            node_to_facility[node_id] = facility_id
        distances, paths = nx.multi_source_dijkstra(
            augmented,
            [super_source],
            weight="travel_time_s",
        )
    else:
        distances = {}
        paths = {}
        node_to_facility = {}

    results: list[AccessibilityResult] = []
    for cell_id, population_node in population_nodes.items():
        pop_connector_m = snapping_distances_m.get(cell_id, 0.0)
        pop_connector_s = pop_connector_m / facility_connector_speed_mps
        if population_node not in distances:
            results.append(AccessibilityResult(
                cell_id=cell_id,
                population=populations.get(cell_id, 0.0),
                road_node=population_node,
                snapping_distance_m=pop_connector_m,
                nearest_facility_id=None,
                network_travel_time_s=None,
                connector_travel_time_s=pop_connector_s,
                total_travel_time_s=None,
                reachability_status=ReachabilityStatus.UNREACHABLE,
            ))
            continue
        total_with_super_source = distances[population_node]
        path = paths.get(population_node, ())
        nearest = None
        for node in reversed(path):
            if node in node_to_facility:
                nearest = node_to_facility[node]
                break
        facility_connector_m = (
            facility_snapping_distances_m.get(nearest, 0.0)
            if nearest is not None
            else 0.0
        )
        facility_connector_s = facility_connector_m / facility_connector_speed_mps
        network_time = max(
            0.0,
            total_with_super_source - facility_connector_s,
        )
        total_time = network_time + facility_connector_s + pop_connector_s
        results.append(AccessibilityResult(
            cell_id=cell_id,
            population=populations.get(cell_id, 0.0),
            road_node=population_node,
            snapping_distance_m=pop_connector_m,
            nearest_facility_id=nearest,
            network_travel_time_s=network_time,
            connector_travel_time_s=pop_connector_s,
            total_travel_time_s=total_time,
            reachability_status=ReachabilityStatus.REACHABLE,
        ))
    return results


def coverage_summary(
    results: list[AccessibilityResult],
    total_valid_population: float,
    threshold_minutes: int,
    unsnapped_population: float,
) -> CoverageSummary:
    reachable = [
        result
        for result in results
        if result.reachability_status == ReachabilityStatus.REACHABLE
        and result.total_travel_time_s is not None
    ]
    threshold_s = threshold_minutes * 60
    covered = sum(
        result.population
        for result in reachable
        if result.total_travel_time_s is not None
        and result.total_travel_time_s <= threshold_s
    )
    unreachable = sum(
        result.population
        for result in results
        if result.reachability_status == ReachabilityStatus.UNREACHABLE
    )
    reachable_population = sum(result.population for result in reachable)
    outside = max(0.0, reachable_population - covered)
    covered = min(covered, total_valid_population)
    outside = min(outside, total_valid_population)
    coverage_percent = (
        100.0 * covered / total_valid_population
        if total_valid_population > 0
        else 0.0
    )
    reachable_times = [
        float(result.total_travel_time_s)
        for result in reachable
        if result.total_travel_time_s is not None
    ]
    reachable_weights = [
        result.population
        for result in reachable
        if result.total_travel_time_s is not None
    ]
    mean = (
        float(np.average(reachable_times, weights=reachable_weights))
        if reachable_weights
        else None
    )
    median = weighted_median(reachable_times, reachable_weights)
    p25 = weighted_percentile(reachable_times, reachable_weights, 25)
    p75 = weighted_percentile(reachable_times, reachable_weights, 75)
    p90 = weighted_percentile(reachable_times, reachable_weights, 90)
    intervals = (
        ("0-15", 0, 15 * 60),
        ("15-30", 15 * 60, 30 * 60),
        ("30-45", 30 * 60, 45 * 60),
        ("45-60", 45 * 60, 60 * 60),
        ("60-90", 60 * 60, 90 * 60),
        ("90-120", 90 * 60, 120 * 60),
        ("over-120", 120 * 60, float("inf")),
    )
    interval_population = {}
    for label, lower_s, upper_s in intervals:
        interval_population[label] = sum(
            result.population
            for result in reachable
            if result.total_travel_time_s is not None
            and lower_s <= result.total_travel_time_s
            and (
                upper_s == float("inf")
                or result.total_travel_time_s < upper_s
            )
        )
    return CoverageSummary(
        threshold_min=threshold_minutes,
        total_valid_population=total_valid_population,
        covered_population=covered,
        outside_population=outside,
        unreachable_population=unreachable,
        unsnapped_population=unsnapped_population,
        reachable_population=reachable_population,
        coverage_percent=coverage_percent,
        weighted_mean_travel_time_s=mean,
        weighted_median_travel_time_s=median,
        weighted_p25_travel_time_s=p25,
        weighted_p75_travel_time_s=p75,
        weighted_p90_travel_time_s=p90,
        interval_population=interval_population,
    )


def weighted_median(values: list[float], weights: list[float]) -> float | None:
    if not values:
        return None
    ordered = sorted(zip(values, weights, strict=True), key=lambda item: item[0])
    total = sum(weights)
    cumulative = 0.0
    for value, weight in ordered:
        cumulative += weight
        if cumulative >= total / 2:
            return value
    return ordered[-1][0]


def weighted_percentile(
    values: list[float],
    weights: list[float],
    percentile: float,
) -> float | None:
    if not values:
        return None
    ordered = sorted(zip(values, weights, strict=True), key=lambda item: item[0])
    total = sum(weights)
    target = total * percentile / 100
    cumulative = 0.0
    for value, weight in ordered:
        cumulative += weight
        if cumulative >= target:
            return value
    return ordered[-1][0]
