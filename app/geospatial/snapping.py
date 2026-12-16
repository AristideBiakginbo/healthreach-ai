"""Projected-CRS nearest-neighbor snapping."""

from typing import Literal

import numpy as np
from scipy.spatial import cKDTree

from app.geospatial.schemas import SnappingRecord


def build_node_tree(
    nodes: dict[str, tuple[float, float]],
) -> tuple[cKDTree, list[str], np.ndarray]:
    node_ids = list(nodes)
    coordinates = np.array([nodes[node_id] for node_id in node_ids], dtype=float)
    if coordinates.size == 0:
        raise ValueError("Road graph has no coordinates")
    return cKDTree(coordinates), node_ids, coordinates


def snap_points(
    points: list[tuple[str, float, float]],
    nodes: dict[str, tuple[float, float]],
    maximum_distance_m: float,
    source_type: Literal["population", "facility"],
) -> tuple[list[SnappingRecord], dict[str, str]]:
    if not nodes:
        no_node_records = [
            SnappingRecord(
                source_id=source_id,
                source_type=source_type,
                longitude=longitude,
                latitude=latitude,
                road_node=None,
                snapping_distance_m=None,
                status="no_node",
            )
            for source_id, longitude, latitude in points
        ]
        return no_node_records, {}
    tree, node_ids, _ = build_node_tree(nodes)
    records: list[SnappingRecord] = []
    mapping: dict[str, str] = {}
    for source_id, longitude, latitude in points:
        if not np.isfinite(longitude) or not np.isfinite(latitude):
            records.append(SnappingRecord(
                source_id=source_id,
                source_type=source_type,
                longitude=longitude,
                latitude=latitude,
                road_node=None,
                snapping_distance_m=None,
                status="invalid",
            ))
            continue
        distances, indexes = tree.query(np.array([longitude, latitude]), k=1)
        distance_m = float(distances)
        node_id = node_ids[int(indexes)]
        if not np.isfinite(distance_m):
            status = "no_node"
            node_id_result = None
        elif distance_m > maximum_distance_m:
            status = "beyond_maximum"
            node_id_result = None
        else:
            status = "snapped"
            node_id_result = node_id
            mapping[source_id] = node_id
        records.append(SnappingRecord(
            source_id=source_id,
            source_type=source_type,
            longitude=longitude,
            latitude=latitude,
            road_node=node_id_result,
            snapping_distance_m=distance_m,
            status=status,
        ))
    return records, mapping
