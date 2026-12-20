"""Controlled geospatial accessibility fixtures."""

from pathlib import Path

import geopandas as gpd
import networkx as nx
import numpy as np
import rasterio
from rasterio.transform import from_origin
from shapely.geometry import box

from app.data_engineering.providers.pbf import parse_osm_oneway
from app.geospatial.accessibility import compute_accessibility, coverage_summary
from app.geospatial.network import apply_travel_times, parse_speed_limit
from app.geospatial.population import raster_to_population_cells
from app.geospatial.schemas import ReachabilityStatus
from app.geospatial.snapping import snap_points


def test_one_way_and_reverse_direction_parsing() -> None:
    assert parse_osm_oneway(True) == (True, False)
    assert parse_osm_oneway("yes") == (True, False)
    assert parse_osm_oneway("-1") == (True, True)
    assert parse_osm_oneway(False) == (False, False)


def test_bidirectional_fixture() -> None:
    graph = nx.MultiDiGraph()
    graph.add_edge("A", "B", length_m=100.0, road_type="primary", speed_kmh=None)
    graph.add_edge("B", "A", length_m=100.0, road_type="primary", speed_kmh=None)
    weighted = apply_travel_times(graph)
    assert weighted.has_edge("A", "B")
    assert weighted.has_edge("B", "A")


def test_asymmetric_directed_routing() -> None:
    graph = nx.MultiDiGraph()
    graph.add_edge("A", "B", length_m=100.0, road_type="primary", speed_kmh=50)
    graph.add_edge("B", "C", length_m=100.0, road_type="primary", speed_kmh=50)
    weighted = apply_travel_times(graph)
    forward = nx.shortest_path_length(
        weighted,
        "A",
        "C",
        weight="travel_time_s",
    )
    reverse = nx.shortest_path_length(
        weighted.reverse(copy=False),
        "C",
        "A",
        weight="travel_time_s",
    )
    assert forward == reverse
    assert nx.has_path(weighted, "C", "A") is False


def test_parallel_edges_keep_shortest_weight() -> None:
    graph = nx.MultiDiGraph()
    graph.add_edge("A", "B", length_m=100.0, road_type="primary", speed_kmh=50)
    graph.add_edge("A", "B", length_m=50.0, road_type="service", speed_kmh=50)
    weighted = apply_travel_times(graph)
    assert weighted.number_of_edges("A", "B") == 2
    assert nx.shortest_path_length(
        weighted,
        "A",
        "B",
        weight="travel_time_s",
    ) == 3.6


def test_disconnected_population_is_unreachable() -> None:
    graph = nx.MultiDiGraph()
    graph.add_edge("A", "B", length_m=100.0, road_type="primary", speed_kmh=50)
    weighted = apply_travel_times(graph)
    results = compute_accessibility(
        weighted,
        {"pop-1": "C"},
        {"facility-1": "A"},
        {"pop-1": 100.0},
        {"pop-1": 0.0},
        {"facility-1": 0.0},
    )
    assert results[0].reachability_status == ReachabilityStatus.UNREACHABLE


def test_snapping_distance_limit() -> None:
    records, mapping = snap_points(
        [("pop-1", 100.0, 100.0)],
        {"node-1": (100.0, 100.0), "node-2": (10000.0, 10000.0)},
        maximum_distance_m=500.0,
        source_type="population",
    )
    assert mapping["pop-1"] == "node-1"
    assert records[0].status == "snapped"

    records, mapping = snap_points(
        [("pop-2", 100.0, 100.0)],
        {"node-1": (10000.0, 10000.0)},
        maximum_distance_m=500.0,
        source_type="population",
    )
    assert mapping == {}
    assert records[0].status == "beyond_maximum"


def test_speed_limit_parsing() -> None:
    assert parse_speed_limit("50") == 50.0
    assert parse_speed_limit("30 mph") == 48.28032
    assert parse_speed_limit("0") is None
    assert parse_speed_limit("unknown") is None


def test_coverage_partition_and_conservation() -> None:
    graph = nx.MultiDiGraph()
    graph.add_edge("B", "A", length_m=100.0, road_type="primary", speed_kmh=50)
    weighted = apply_travel_times(graph)
    results = compute_accessibility(
        weighted,
        {"pop-1": "B"},
        {"facility-1": "A"},
        {"pop-1": 100.0},
        {"pop-1": 0.0},
        {"facility-1": 0.0},
    )
    summary = coverage_summary(results, 100.0, 30, 0.0)
    assert summary.covered_population == 100.0
    assert summary.coverage_percent == 100.0
    assert (
        summary.covered_population
        + summary.outside_population
        + summary.unreachable_population
        + summary.unsnapped_population
        == summary.total_valid_population
    )


def test_population_raster_nodata_and_conservation(tmp_path: Path) -> None:
    raster_path = tmp_path / "population.tif"
    boundary_path = tmp_path / "boundary.geojson"
    values = np.array([[10.0, 20.0], [-99999.0, 30.0]], dtype=np.float32)
    with rasterio.open(
        raster_path,
        "w",
        driver="GTiff",
        height=2,
        width=2,
        count=1,
        dtype="float32",
        crs="EPSG:4326",
        transform=from_origin(0, 2, 1, 1),
        nodata=-99999.0,
    ) as raster:
        raster.write(values, 1)
    boundary = gpd.GeoDataFrame(
        geometry=[box(0, 0, 2, 2)],
        crs="EPSG:4326",
    )
    boundary.to_file(boundary_path, driver="GeoJSON")
    cells, excluded = raster_to_population_cells(
        raster_path,
        "test-area",
        boundary_path,
        2025,
    )
    assert sum(cell.population for cell in cells) == 60.0
    assert excluded == 0.0


def test_projected_population_raster_transforms_to_wgs84(tmp_path: Path) -> None:
    raster_path = tmp_path / "projected-population.tif"
    boundary_path = tmp_path / "boundary.geojson"
    values = np.array([[10.0, 20.0], [30.0, 40.0]], dtype=np.float32)
    with rasterio.open(
        raster_path,
        "w",
        driver="GTiff",
        height=2,
        width=2,
        count=1,
        dtype="float32",
        crs="EPSG:32631",
        transform=from_origin(500000, 1002000, 1000, 1000),
        nodata=-99999.0,
    ) as raster:
        raster.write(values, 1)
    projected_boundary = gpd.GeoSeries(
        [box(500000, 1000000, 502000, 1002000)],
        crs="EPSG:32631",
    ).to_crs("EPSG:4326")
    gpd.GeoDataFrame(
        geometry=projected_boundary,
        crs="EPSG:4326",
    ).to_file(boundary_path, driver="GeoJSON")

    cells, excluded = raster_to_population_cells(
        raster_path,
        "projected-area",
        boundary_path,
        2025,
    )

    assert len(cells) == 4
    assert sum(cell.population for cell in cells) == 100
    assert excluded == 0
    assert all(-180 <= cell.longitude <= 180 for cell in cells)
    assert all(-90 <= cell.latitude <= 90 for cell in cells)


def test_weighted_percentiles_and_intervals() -> None:
    graph = nx.MultiDiGraph()
    graph.add_edge("B", "A", length_m=100.0, road_type="primary", speed_kmh=50)
    weighted = apply_travel_times(graph)
    results = compute_accessibility(
        weighted,
        {"pop-1": "B"},
        {"facility-1": "A"},
        {"pop-1": 100.0},
        {"pop-1": 0.0},
        {"facility-1": 0.0},
    )
    summary = coverage_summary(results, 100.0, 30, 0.0)
    assert summary.weighted_p25_travel_time_s is not None
    assert summary.weighted_p90_travel_time_s is not None
    assert sum(summary.interval_population.values()) == 100.0


def test_invalid_snapping_geometry_is_distinguished() -> None:
    records, mapping = snap_points(
        [("pop-invalid", float("nan"), 100.0)],
        {"node-1": (100.0, 100.0)},
        maximum_distance_m=500.0,
        source_type="population",
    )
    assert mapping == {}
    assert records[0].status == "invalid"
