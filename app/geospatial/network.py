"""Road graph loading, integrity, and travel-time weights."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from pathlib import Path

import networkx as nx
from pyproj import CRS, Transformer
from pyproj.exceptions import CRSError

from app.data_engineering.schemas import (
    DatasetCatalogRecord,
    DatasetStatus,
    ValidationStatus,
)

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
SHA256_PATTERN = re.compile(r"^sha256:[0-9a-f]{64}$")


@dataclass(frozen=True)
class AuthoritativeGraphCRSDeclaration:
    """A catalog CRS tied to a validated record and the exact graph bytes."""

    crs: str
    study_area_id: str
    dataset_id: str
    source_organization: str
    source_url: str | None
    data_format: str
    availability_status: str
    validation_status: str
    file_checksum: str
    verified_checksum: str

    @classmethod
    def from_catalog_record(
        cls,
        record: DatasetCatalogRecord,
        study_area_id: str,
        verified_sha256: str,
    ) -> AuthoritativeGraphCRSDeclaration | None:
        """Create a declaration only when a validated catalog record matches this file."""

        checksum = f"sha256:{verified_sha256.casefold()}"
        declaration = cls(
            crs=record.crs or "",
            study_area_id=study_area_id,
            dataset_id=record.dataset_id,
            source_organization=record.source_organization,
            source_url=record.source_url,
            data_format=record.data_format,
            availability_status=str(record.availability_status),
            validation_status=str(record.validation_status),
            file_checksum=record.file_checksum or "",
            verified_checksum=checksum,
        )
        return declaration if declaration.is_authoritative else None

    @property
    def is_authoritative(self) -> bool:
        return (
            self.dataset_id == f"{self.study_area_id}-roads"
            and bool(self.crs.strip())
            and bool(self.source_organization.strip())
            and bool(self.source_url and self.source_url.strip())
            and self.data_format.casefold() == "graphml"
            and self.availability_status == DatasetStatus.VALIDATED
            and self.validation_status == ValidationStatus.VALIDATED
            and bool(SHA256_PATTERN.fullmatch(self.file_checksum.casefold()))
            and self.file_checksum.casefold() == self.verified_checksum
        )

    @property
    def provenance(self) -> str:
        return f"validated_catalog:{self.dataset_id}:{self.verified_checksum}"


def load_graph(
    path: str | Path,
    declared_crs: str | AuthoritativeGraphCRSDeclaration | None = None,
) -> nx.MultiDiGraph:
    graph = nx.read_graphml(
        path,
        node_type=str,
        force_multigraph=True,
    )
    if not graph.is_directed() or not isinstance(graph, nx.MultiDiGraph):
        raise ValueError("Accessibility road graph must be a directed MultiDiGraph")
    normalize_graph_coordinates(graph, declared_crs)
    normalize_edge_attributes(graph)
    return graph


def normalize_graph_coordinates(
    graph: nx.MultiDiGraph,
    declared_crs: str | AuthoritativeGraphCRSDeclaration | None = None,
) -> nx.MultiDiGraph:
    """Normalize graph-node x/y coordinates to WGS84 using an explicit CRS."""

    has_embedded_crs = graph.graph.get("crs") is not None
    source_crs = validate_graph_crs(graph, declared_crs)
    transformer = Transformer.from_crs(source_crs, "EPSG:4326", always_xy=True)
    if not graph.number_of_nodes():
        raise ValueError("Road graph has no nodes")
    for node_id, data in graph.nodes(data=True):
        try:
            x = float(data["x"])
            y = float(data["y"])
        except (KeyError, TypeError, ValueError) as error:
            raise ValueError(f"Road node {node_id} has invalid x/y coordinates") from error
        if not math.isfinite(x) or not math.isfinite(y):
            raise ValueError(f"Road node {node_id} has non-finite x/y coordinates")
        longitude, latitude = transformer.transform(x, y)
        if (
            not math.isfinite(longitude)
            or not math.isfinite(latitude)
            or not -180 <= longitude <= 180
            or not -90 <= latitude <= 90
        ):
            raise ValueError(f"Road node {node_id} is outside valid WGS84 coordinate bounds")
        data["x"] = longitude
        data["y"] = latitude

    graph.graph["healthreach_source_crs"] = source_crs.to_string()
    graph.graph["healthreach_crs_provenance"] = (
        "embedded_graphml"
        if has_embedded_crs
        else declared_crs.provenance
        if isinstance(declared_crs, AuthoritativeGraphCRSDeclaration)
        else "unavailable"
    )
    graph.graph["crs"] = "EPSG:4326"
    return graph


def validate_graph_crs(
    graph: nx.MultiDiGraph,
    declared_crs: str | AuthoritativeGraphCRSDeclaration | None = None,
) -> CRS:
    """Require embedded graph CRS and validate optional declared metadata."""

    graph_crs_value = graph.graph.get("crs")
    if isinstance(declared_crs, AuthoritativeGraphCRSDeclaration):
        if not declared_crs.is_authoritative:
            raise ValueError(
                "External road graph CRS declaration lacks validated, matching provenance"
            )
        declared_crs_value: str | None = declared_crs.crs
    else:
        declared_crs_value = declared_crs

    if graph_crs_value is None and not isinstance(
        declared_crs,
        AuthoritativeGraphCRSDeclaration,
    ):
        raise ValueError("Road graph is missing required embedded CRS metadata")
    try:
        graph_crs = (
            CRS.from_user_input(graph_crs_value)
            if graph_crs_value is not None
            else CRS.from_user_input(declared_crs_value)
        )
        declared = CRS.from_user_input(declared_crs_value) if declared_crs_value else None
    except (CRSError, TypeError, ValueError) as error:
        raise ValueError("Road graph CRS metadata is invalid") from error

    if declared is not None and not graph_crs.equals(declared):
        raise ValueError("Graph CRS conflicts with the declared road dataset CRS")
    return graph_crs


def validate_metric_crs(metric_crs: str) -> CRS:
    """Require a projected CRS whose horizontal axes are measured in metres."""

    crs = CRS.from_user_input(metric_crs)
    if not crs.is_projected:
        raise ValueError("Spatial distance operations require a projected metric CRS")
    if any(
        axis.unit_conversion_factor is None
        or not math.isclose(axis.unit_conversion_factor, 1.0, rel_tol=0, abs_tol=1e-12)
        for axis in crs.axis_info[:2]
    ):
        raise ValueError("Spatial distance operations require metre-based CRS axes")
    return crs


def normalize_edge_attributes(graph: nx.MultiDiGraph) -> nx.MultiDiGraph:
    """Map supported OSMnx edge fields onto the Phase 3 road-edge contract."""

    for source, target, key, data in graph.edges(keys=True, data=True):
        if "length_m" not in data and "length" in data:
            try:
                data["length_m"] = float(data["length"])
            except (TypeError, ValueError) as error:
                raise ValueError(
                    f"Invalid road length for edge {source}->{target} key {key}"
                ) from error
        if "road_type" not in data and "highway" in data:
            road_type = data["highway"]
            if isinstance(road_type, (list, tuple, set)):
                road_type = sorted(str(value) for value in road_type)[0]
            data["road_type"] = str(road_type)
        if "speed_kmh" not in data:
            data["speed_kmh"] = parse_speed_limit(data.get("maxspeed"))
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
            speed = profile.get(
                str(data.get("road_type", "unknown")),
                profile.get("_default", 35.0),
            )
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
