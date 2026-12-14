"""Study-area accessibility orchestration."""

from functools import lru_cache
from pathlib import Path
from time import perf_counter

import geopandas as gpd
from pyproj import Transformer

from app.geospatial.accessibility import compute_accessibility, coverage_summary
from app.geospatial.network import apply_travel_times, load_graph
from app.geospatial.population import raster_to_population_cells
from app.geospatial.schemas import AccessibilityResult, ReachabilityStatus
from app.geospatial.snapping import snap_points


@lru_cache(maxsize=8)
def run_accessibility(
    study_area_id: str,
    study_area_directory: str | Path,
    threshold_minutes: tuple[int, ...] = (15, 30, 45, 60, 90, 120),
    facility_types: tuple[str, ...] = (),
    maximum_population_snap_m: float = 5000.0,
    maximum_facility_snap_m: float = 5000.0,
    connector_speed_mps: float = 1.4,
) -> dict[str, object]:
    """Run a bounded, reversible accessibility analysis."""

    timing: dict[str, float] = {}
    started = perf_counter()
    directory = Path(study_area_directory)
    boundary_path = directory / "administrative.geojson"
    population_path = directory / "population.tif"
    facilities_path = directory / "facilities.geojson"
    graph_path = directory / "roads.graphml"

    graph_started = perf_counter()
    graph = apply_travel_times(load_graph(graph_path))
    timing["graph_load_s"] = perf_counter() - graph_started

    population_started = perf_counter()
    cells, excluded_population = raster_to_population_cells(
        population_path,
        study_area_id,
        boundary_path,
        2025,
    )
    timing["population_preprocess_s"] = perf_counter() - population_started

    facilities = gpd.read_file(facilities_path).to_crs("EPSG:4326")
    if facility_types:
        facilities = facilities[
            facilities["facility_type"].isin(facility_types)
        ].copy()

    boundary = gpd.read_file(boundary_path).to_crs("EPSG:4326")
    bounds = boundary.total_bounds
    longitude = (float(bounds[0]) + float(bounds[2])) / 2
    latitude = (float(bounds[1]) + float(bounds[3])) / 2
    zone = max(1, min(60, int((longitude + 180) // 6) + 1))
    epsg = (32600 if latitude >= 0 else 32700) + zone
    geographic_to_projected = Transformer.from_crs(
        "EPSG:4326",
        f"EPSG:{epsg}",
        always_xy=True,
    )

    projected_nodes: dict[str, tuple[float, float]] = {}
    for node_id, data in graph.nodes(data=True):
        longitude = float(data.get("x", 0))
        latitude = float(data.get("y", 0))
        projected_x, projected_y = geographic_to_projected.transform(
            longitude,
            latitude,
        )
        projected_nodes[str(node_id)] = (projected_x, projected_y)

    snapping_started = perf_counter()
    population_points = [
        (
            cell.cell_id,
            *geographic_to_projected.transform(cell.longitude, cell.latitude),
        )
        for cell in cells
    ]
    population_snap_records, population_nodes = snap_points(
        population_points,
        projected_nodes,
        maximum_population_snap_m,
        "population",
    )
    population_populations = {
        cell.cell_id: cell.population
        for cell in cells
    }
    population_node_distances = {
        record.source_id: record.snapping_distance_m or 0.0
        for record in population_snap_records
        if record.road_node is not None
    }

    facility_points = [
        (
            str(row["source_id"]),
            *geographic_to_projected.transform(
                float(row.geometry.centroid.x),
                float(row.geometry.centroid.y),
            ),
        )
        for _, row in facilities.iterrows()
    ]
    facility_snap_records, facility_nodes = snap_points(
        facility_points,
        projected_nodes,
        maximum_facility_snap_m,
        "facility",
    )
    facility_node_distances = {
        record.source_id: record.snapping_distance_m or 0.0
        for record in facility_snap_records
        if record.road_node is not None
    }
    timing["snapping_s"] = perf_counter() - snapping_started

    routing_started = perf_counter()
    results = compute_accessibility(
        graph,
        population_nodes,
        facility_nodes,
        population_populations,
        population_node_distances,
        facility_node_distances,
        connector_speed_mps,
    )
    unsnapped_cells = [
        record
        for record in population_snap_records
        if record.status != "snapped"
    ]
    unsnapped_population = sum(
        population_populations.get(record.source_id, 0.0)
        for record in unsnapped_cells
    )
    for record in unsnapped_cells:
        results.append(AccessibilityResult(
            cell_id=record.source_id,
            population=population_populations.get(record.source_id, 0.0),
            road_node=None,
            snapping_distance_m=record.snapping_distance_m,
            nearest_facility_id=None,
            network_travel_time_s=None,
            connector_travel_time_s=None,
            total_travel_time_s=None,
            reachability_status=ReachabilityStatus.UNSNAPPED,
        ))
    total_valid_population = sum(population_populations.values())
    timing["routing_s"] = perf_counter() - routing_started

    coverage = [
        coverage_summary(
            results,
            total_valid_population,
            threshold,
            unsnapped_population,
        ).model_dump(mode="json")
        for threshold in threshold_minutes
    ]
    timing["total_s"] = perf_counter() - started

    reachable_times = [
        float(result.total_travel_time_s)
        for result in results
        if result.total_travel_time_s is not None
        and result.reachability_status == ReachabilityStatus.REACHABLE
    ]
    return {
        "study_area_id": study_area_id,
        "algorithm_version": "healthreach-accessibility-v1",
        "travel_mode": "driving",
        "connector_model": "distance / 1.4 m/s",
        "maximum_population_snap_m": maximum_population_snap_m,
        "maximum_facility_snap_m": maximum_facility_snap_m,
        "demand_cell_count": len(cells),
        "total_valid_population": total_valid_population,
        "excluded_population": excluded_population,
        "unsnapped_population": unsnapped_population,
        "selected_mapped_facility_count": len(facility_nodes),
        "snapped_facility_count": len(facility_nodes),
        "coverage": coverage,
        "reachability_counts": {
            status.value: sum(
                1
                for result in results
                if result.reachability_status == status
            )
            for status in ReachabilityStatus
        },
        "population_reachability": {
            status.value: sum(
                result.population
                for result in results
                if result.reachability_status == status
            )
            for status in ReachabilityStatus
        },
        "weighted_travel_time_seconds": {
            "sample_count": len(reachable_times),
        },
        "timing_seconds": timing,
        "limitations": (
            "OSM coverage may be incomplete.",
            "Population is modeled and snapped to the road graph.",
            "Travel speeds are parsed limits or documented road-category estimates.",
            "Connector costs are modeling assumptions.",
            "Network times do not establish actual service availability.",
        ),
    }
