"""Road graph loading, integrity, and travel-time weights."""

import math
from pathlib import Path

import networkx as nx

ROAD_SPEEDS_KMH: dict[str, float] = {
    "motorway": 100.0,
    "trunk": 85.0,
    "primary": 70.0,
    "secondary": 55.0,
    "tertiary": 45.0,
    "unclassified": 35.0,
    "residential": 25.0,
    "service": 15.0,
}


def load_graph(path: str | Path) -> nx.MultiDiGraph:
    graph = nx.read_graphml(
        path,
        node_type=str,
        force_multigraph=True,
    )
    if not graph.is_directed() or not isinstance(graph, nx.MultiDiGraph):
        raise ValueError("Accessibility road graph must be a directed MultiDiGraph")
    return graph


def parse_speed_limit(value: object) -> float | None:
    if value is None:
        return None
    text = str(value).strip().lower().replace("mph", " mph").replace("km/h", " km/h")
    tokens = text.split()
    try:
        speed = float(tokens[0])
    except (ValueError, IndexError):
        return None
    if "mph" in text:
        speed *= 1.609344
    if not math.isfinite(speed) or speed <= 0 or speed > 200:
        return None
    return speed


def apply_travel_times(
    graph: nx.MultiDiGraph,
    road_speed_profile: dict[str, float] | None = None,
) -> nx.MultiDiGraph:
    profile = {
        **ROAD_SPEEDS_KMH,
        **(road_speed_profile or {}),
    }
    weighted = graph.copy()
    for source, target, key, data in weighted.edges(keys=True, data=True):
        length_m = float(data.get("length_m", 0) or 0)
        if not length_m > 0:
            raise ValueError(
                f"Invalid road length for edge {source}->{target} key {key}"
            )
        recorded = parse_speed_limit(data.get("speed_kmh"))
        if recorded is not None:
            speed = recorded
            provenance = "recorded"
        else:
            speed = profile.get(str(data.get("road_type", "unknown")), 35.0)
            provenance = "estimated"
        travel_time_s = 3.6 * length_m / speed
        if not travel_time_s > 0:
            raise ValueError(
                f"Invalid travel-time weight for edge {source}->{target} key {key}"
            )
        data["speed_kmh"] = speed
        data["speed_source"] = provenance
        data["travel_time_s"] = travel_time_s
    return weighted
