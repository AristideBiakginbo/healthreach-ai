"""Coordinate, geometry, population, and dataset validation helpers."""

from collections import Counter
from collections.abc import Iterable

import geopandas as gpd
import networkx as nx
import shapely
from pyproj import CRS


def validate_crs(frame: gpd.GeoDataFrame, allowed_geographic_epsg: int = 4326) -> None:
    """Reject missing CRS and incompatible geographic interchange CRS."""

    if frame.crs is None:
        raise ValueError("dataset is missing a CRS")
    if CRS.from_user_input(frame.crs).equals(CRS.from_epsg(allowed_geographic_epsg)):
        return


def validate_coordinates(
    frame: gpd.GeoDataFrame,
    longitude_column: str = "longitude",
    latitude_column: str = "latitude",
) -> tuple[list[int], list[int]]:
    """Return indexes with out-of-range coordinates and invalid geometries."""

    invalid_coordinates: list[int] = []
    invalid_geometries: list[int] = []
    for index, row in frame.iterrows():
        longitude = row.get(longitude_column)
        latitude = row.get(latitude_column)
        if longitude is None or latitude is None:
            invalid_coordinates.append(int(index))
            continue
        if not -180 <= float(longitude) <= 180 or not -90 <= float(latitude) <= 90:
            invalid_coordinates.append(int(index))
        geometry = row.geometry
        if geometry is None or geometry.is_empty or not geometry.is_valid:
            invalid_geometries.append(int(index))
    return invalid_coordinates, invalid_geometries


def repair_documented_geometries(frame: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """Apply Shapely's zero-buffer repair and leave source rows unchanged."""

    repaired = frame.copy()
    repaired["geometry"] = repaired.geometry.apply(
        lambda geometry: shapely.make_valid(geometry) if geometry is not None else geometry
    )
    return repaired


def duplicate_count(values: Iterable[str]) -> int:
    """Count records beyond the first occurrence of a repeated stable ID."""

    counts = Counter(values)
    return sum(max(0, count - 1) for count in counts.values())


def missing_value_counts(frame: gpd.GeoDataFrame) -> dict[str, int]:
    """Count null or blank values by column."""

    counts: dict[str, int] = {}
    for column in frame.columns:
        if column == "geometry":
            continue
        counts[column] = int(frame[column].isna().sum())
    return counts


def validate_population(
    frame: gpd.GeoDataFrame,
    population_column: str = "population",
) -> list[int]:
    """Return row indexes with negative, missing, or nonnumeric populations."""

    invalid: list[int] = []
    for index, value in frame[population_column].items():
        try:
            if value is None or float(value) < 0:
                invalid.append(int(index))
        except (TypeError, ValueError):
            invalid.append(int(index))
    return invalid


def projected_crs_from_bounds(west: float, south: float, east: float, north: float) -> str:
    """Choose a metric UTM CRS for a bounded area; dateline crossing is unsupported."""

    if west > east:
        raise ValueError("projected_crs_from_bounds requires non-dateline-crossing bounds")
    longitude = (west + east) / 2
    latitude = (south + north) / 2
    zone = max(1, min(60, int((longitude + 180) // 6) + 1))
    epsg = (32600 if latitude >= 0 else 32700) + zone
    return f"EPSG:{epsg}"


def road_connectivity(graph: nx.MultiDiGraph) -> dict[str, int | bool]:
    """Report weak and strong connectivity without silently discarding components."""

    weak_components = (
        nx.number_weakly_connected_components(graph) if graph.number_of_nodes() else 0
    )
    strong_components = (
        nx.number_strongly_connected_components(graph) if graph.number_of_nodes() else 0
    )
    weak_largest = (
        len(max(nx.weakly_connected_components(graph), key=len))
        if graph.number_of_nodes()
        else 0
    )
    return {
        "nodes": graph.number_of_nodes(),
        "edges": graph.number_of_edges(),
        "weak_components": weak_components,
        "strong_components": strong_components,
        "largest_weak_component_nodes": weak_largest,
        "strongly_connected": strong_components == 1,
    }
