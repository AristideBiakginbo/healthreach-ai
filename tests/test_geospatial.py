"""Controlled geospatial accessibility fixtures."""

from pathlib import Path

import geopandas as gpd
import networkx as nx
import numpy as np
import pytest
import rasterio
from pyproj import Transformer
from rasterio.transform import from_origin
from shapely.geometry import box

from app.data_engineering.providers.pbf import parse_osm_oneway
from app.geospatial.accessibility import compute_accessibility, coverage_summary
from app.geospatial.network import apply_travel_times, load_graph, parse_speed_limit
from app.geospatial.population import raster_to_population_cells
from app.geospatial.schemas import ReachabilityStatus
from app.geospatial.snapping import snap_points
from scripts.acquire_real_study_area_offline import read_existing_road_graph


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


def test_load_graph_preserves_wgs84_coordinates_and_edge_weights(tmp_path: Path) -> None:
    graph = nx.MultiDiGraph()
    graph.graph["crs"] = "EPSG:4326"
    graph.add_node("A", x=-6.5, y=32.1)
    graph.add_node("B", x=-6.49, y=32.1)
    graph.add_edge(
        "A",
        "B",
        key=0,
        length_m=123.5,
        road_type="primary",
        speed_kmh=36.0,
        travel_time_s=12.35,
    )
    path = tmp_path / "wgs84.graphml"
    nx.write_graphml(graph, path)

    loaded = load_graph(path)

    assert loaded.nodes["A"]["x"] == -6.5
    assert loaded.nodes["A"]["y"] == 32.1
    edge = loaded["A"]["B"][0]
    assert edge["length_m"] == 123.5
    assert edge["travel_time_s"] == 12.35
    assert loaded.graph["crs"] == "EPSG:4326"
    assert loaded.graph["healthreach_source_crs"] == "EPSG:4326"


def test_load_graph_normalizes_projected_coordinates_and_osmnx_edges(
    tmp_path: Path,
) -> None:
    to_projected = Transformer.from_crs(
        "EPSG:4326",
        "EPSG:32629",
        always_xy=True,
    )
    x_a, y_a = to_projected.transform(-6.5, 32.1)
    x_b, y_b = to_projected.transform(-6.49, 32.1)
    graph = nx.MultiDiGraph()
    graph.graph["crs"] = "EPSG:32629"
    graph.add_node("A", x=x_a, y=y_a)
    graph.add_node("B", x=x_b, y=y_b)
    graph.add_edge("A", "B", key=0, length=120.0, highway="residential", maxspeed="36")
    path = tmp_path / "projected.graphml"
    nx.write_graphml(graph, path)

    loaded = load_graph(path)
    weighted = apply_travel_times(loaded)

    assert loaded.nodes["A"]["x"] == pytest.approx(-6.5, abs=1e-8)
    assert loaded.nodes["A"]["y"] == pytest.approx(32.1, abs=1e-8)
    edge = weighted["A"]["B"][0]
    assert edge["length_m"] == 120.0
    assert edge["road_type"] == "residential"
    assert edge["travel_time_s"] == 12.0
    assert loaded.graph["healthreach_source_crs"] == "EPSG:32629"


def test_load_graph_requires_embedded_crs_even_when_declared(tmp_path: Path) -> None:
    graph = nx.MultiDiGraph()
    graph.add_node("A", x=-6.5, y=32.1)
    path = tmp_path / "unknown-crs.graphml"
    nx.write_graphml(graph, path)

    with pytest.raises(ValueError, match="missing required embedded CRS"):
        load_graph(path)

    with pytest.raises(ValueError, match="missing required embedded CRS"):
        load_graph(path, declared_crs="EPSG:4326")


@pytest.mark.parametrize("crs", ["not-a-crs", "unknown-crs"])
def test_load_graph_rejects_malformed_or_unknown_embedded_crs(
    tmp_path: Path,
    crs: str,
) -> None:
    graph = nx.MultiDiGraph()
    graph.graph["crs"] = crs
    graph.add_node("A", x=-6.5, y=32.1)
    path = tmp_path / "invalid-crs.graphml"
    nx.write_graphml(graph, path)

    with pytest.raises(ValueError, match="CRS metadata is invalid"):
        load_graph(path)


def test_load_graph_rejects_conflicting_declared_crs(tmp_path: Path) -> None:
    graph = nx.MultiDiGraph()
    graph.graph["crs"] = "EPSG:4326"
    graph.add_node("A", x=-6.5, y=32.1)
    path = tmp_path / "conflicting-crs.graphml"
    nx.write_graphml(graph, path)

    with pytest.raises(ValueError, match="conflicts"):
        load_graph(path, declared_crs="EPSG:32629")


def test_offline_loader_preserves_existing_projected_graph_crs_and_edges(
    tmp_path: Path,
) -> None:
    to_projected = Transformer.from_crs(
        "EPSG:4326",
        "EPSG:32629",
        always_xy=True,
    )
    x, y = to_projected.transform(-6.5, 32.1)
    graph = nx.MultiDiGraph()
    graph.graph["crs"] = "EPSG:32629"
    graph.add_node("A", x=x, y=y)
    graph.add_node("B", x=x + 100, y=y)
    graph.add_edge("A", "B", key=0, length_m=100.25, travel_time_s=12.75)
    path = tmp_path / "existing-projected.graphml"
    nx.write_graphml(graph, path)

    loaded = read_existing_road_graph(path, declared_crs="EPSG:32629")

    assert loaded.graph["crs"] == "EPSG:32629"
    assert loaded.nodes["A"]["x"] == pytest.approx(x)
    assert loaded.nodes["A"]["y"] == pytest.approx(y)
    assert loaded["A"]["B"][0]["length_m"] == 100.25
    assert loaded["A"]["B"][0]["travel_time_s"] == 12.75


@pytest.mark.parametrize(
    ("embedded_crs", "declared_crs", "message"),
    [
        (None, None, "missing required embedded CRS"),
        (None, "EPSG:4326", "missing required embedded CRS"),
        ("not-a-crs", None, "CRS metadata is invalid"),
        ("EPSG:4326", "EPSG:32629", "conflicts"),
    ],
)
def test_offline_loader_rejects_missing_invalid_or_conflicting_crs(
    tmp_path: Path,
    embedded_crs: str | None,
    declared_crs: str | None,
    message: str,
) -> None:
    graph = nx.MultiDiGraph()
    if embedded_crs is not None:
        graph.graph["crs"] = embedded_crs
    graph.add_node("A", x=1.0, y=2.0)
    graph.add_edge("A", "A", length_m=1.0)
    path = tmp_path / "existing-graph.graphml"
    nx.write_graphml(graph, path)

    with pytest.raises(ValueError, match=message):
        read_existing_road_graph(path, declared_crs)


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


@pytest.mark.parametrize(
    "nodes",
    [
        {"z-node": (-1.0, 0.0), "a-node": (1.0, 0.0)},
        {"a-node": (1.0, 0.0), "z-node": (-1.0, 0.0)},
    ],
)
def test_snapping_ties_use_stable_node_id_with_insertion_order_independence(
    nodes: dict[str, tuple[float, float]],
) -> None:
    for _ in range(3):
        records, mapping = snap_points(
            [("point", 0.0, 0.0)],
            nodes,
            maximum_distance_m=1.0,
            source_type="population",
        )

        assert mapping == {"point": "a-node"}
        assert records[0].road_node == "a-node"
        assert records[0].snapping_distance_m == pytest.approx(1.0)
        assert records[0].status == "snapped"


def test_nearest_snap_without_a_tie_is_unchanged() -> None:
    records, mapping = snap_points(
        [("point", 0.25, 0.0)],
        {"farther": (1.0, 0.0), "nearest": (0.0, 0.0)},
        maximum_distance_m=1.0,
        source_type="population",
    )

    assert mapping == {"point": "nearest"}
    assert records[0].snapping_distance_m == pytest.approx(0.25)
    assert records[0].status == "snapped"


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
