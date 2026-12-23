"""Projected-CRS nearest-neighbor snapping."""

from typing import Literal

import numpy as np
from scipy.spatial import cKDTree

from app.geospatial.schemas import SnappingRecord

SNAP_TIE_TOLERANCE_M = 1e-6


def build_node_tree(
    nodes: dict[str, tuple[float, float]],
) -> tuple[cKDTree, list[str], np.ndarray]:
    node_ids = sorted(nodes)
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
    tree, node_ids, coordinates = build_node_tree(nodes)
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
        point = np.array([longitude, latitude])
        distances, indexes = tree.query(point, k=2)
        distance_m = float(distances[0])
        nearest_index = int(indexes[0])
        node_id = node_ids[nearest_index]
        if (
            len(node_ids) > 1
            and np.isfinite(distances[1])
            and float(distances[1]) - distance_m <= SNAP_TIE_TOLERANCE_M
        ):
            tied_indexes = tree.query_ball_point(
                point,
                distance_m + SNAP_TIE_TOLERANCE_M,
            )
            tied_distances = {
                index: float(np.linalg.norm(coordinates[index] - point))
                for index in tied_indexes
            }
            tied_indexes = [
                index
                for index, distance in tied_distances.items()
                if distance <= distance_m + SNAP_TIE_TOLERANCE_M
                and distance <= maximum_distance_m
            ]
            if tied_indexes:
                nearest_index = min(tied_indexes, key=lambda index: node_ids[index])
                node_id = node_ids[nearest_index]
                distance_m = tied_distances[nearest_index]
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
