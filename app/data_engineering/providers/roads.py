"""OpenStreetMap road-network adapter."""

from pathlib import Path

import networkx as nx
import osmnx as ox
from pyproj import Transformer
from shapely.geometry import Polygon
from shapely.ops import transform


def fetch_osm_road_network(
    boundary: Polygon,
    destination: str | Path,
    travel_mode: str = "driving",
    buffer_meters: float = 0,
) -> nx.MultiDiGraph:
    """Fetch a bounded OSM road graph and preserve graph direction and edges."""

    if boundary.is_empty or not boundary.is_valid:
        raise ValueError("boundary must be a valid nonempty polygon")
    if travel_mode not in {"driving", "walking", "cycling", "all"}:
        raise ValueError("unsupported travel mode")
    if buffer_meters < 0:
        raise ValueError("buffer_meters must be nonnegative")
    network_boundary = boundary
    if buffer_meters:
        centroid = boundary.centroid
        utm_epsg = (
            32600
            if centroid.y >= 0
            else 32700
        ) + int((centroid.x + 180) // 6) + 1
        to_projected = Transformer.from_crs(
            "EPSG:4326",
            f"EPSG:{utm_epsg}",
            always_xy=True,
        )
        to_geographic = Transformer.from_crs(
            f"EPSG:{utm_epsg}",
            "EPSG:4326",
            always_xy=True,
        )
        projected = transform(to_projected.transform, boundary)
        network_boundary = transform(
            to_geographic.transform,
            projected.buffer(buffer_meters),
        )
    graph = ox.graph_from_polygon(
        network_boundary,
        network_type=travel_mode if travel_mode != "all" else "all",
        truncate_by_edge=True,
        retain_all=True,
    )
    graph = ox.project_graph(graph)
    output = Path(destination)
    output.parent.mkdir(parents=True, exist_ok=True)
    ox.save_graphml(graph, filepath=output)
    return graph
