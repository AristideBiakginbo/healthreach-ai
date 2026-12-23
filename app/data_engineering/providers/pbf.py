"""Offline OpenStreetMap PBF extraction using Pyrosm."""

import hashlib
from datetime import UTC, datetime
from pathlib import Path
from urllib.request import Request, urlopen

import geopandas as gpd
import networkx as nx
from pyrosm import OSM


def sha256_file(path: Path) -> str:
    """Return a SHA256 checksum without loading the file into memory."""

    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def validate_pbf(path: str | Path) -> dict[str, object]:
    """Validate a local PBF file and return bounded provenance metadata."""

    pbf_path = Path(path).resolve()
    if not pbf_path.is_file():
        raise FileNotFoundError(f"Local PBF file not found: {pbf_path}")
    if pbf_path.suffix.lower() != ".pbf":
        raise ValueError("Offline OSM input must be a .osm.pbf or .pbf file")
    if pbf_path.stat().st_size < 16:
        raise ValueError("PBF file is missing required header data")
    return {
        "path": str(pbf_path),
        "size_bytes": pbf_path.stat().st_size,
        "sha256": sha256_file(pbf_path),
        "verified_at": datetime.now(UTC).isoformat(),
    }


def ensure_pbf(
    pbf_path: str | Path,
    source_url: str,
    timeout_seconds: float = 180,
    max_bytes: int = 2_000_000_000,
) -> dict[str, object]:
    """Reuse a valid PBF or stream one source URL to a temporary local file."""

    path = Path(pbf_path)
    if path.is_file():
        return validate_pbf(path)
    if not source_url.startswith("https://"):
        raise ValueError("PBF source URL must use HTTPS")

    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".part")
    request = Request(source_url, headers={"User-Agent": "HealthReach-AI/0.1"})
    downloaded = 0
    with urlopen(request, timeout=timeout_seconds) as response:
        content_length = response.headers.get("Content-Length")
        if content_length is not None and int(content_length) > max_bytes:
            raise RuntimeError("PBF exceeds the configured maximum download size")
        with temporary.open("wb") as destination:
            for chunk in iter(lambda: response.read(1024 * 1024), b""):
                downloaded += len(chunk)
                if downloaded > max_bytes:
                    temporary.unlink(missing_ok=True)
                    raise RuntimeError("PBF exceeds the configured maximum download size")
                destination.write(chunk)
    temporary.replace(path)
    metadata = validate_pbf(path)
    metadata["source_url"] = source_url
    metadata["acquisition_timestamp"] = datetime.now(UTC).isoformat()
    return metadata


HEALTHCARE_TAGS = (
    ("amenity", "hospital"),
    ("amenity", "clinic"),
    ("amenity", "doctors"),
    ("amenity", "health_post"),
    ("healthcare", "hospital"),
    ("healthcare", "clinic"),
    ("healthcare", "doctor"),
    ("healthcare", "health_centre"),
)


def normalize_facility_category(tags: dict[str, object]) -> str:
    """Normalize documented OSM healthcare tags conservatively."""

    for key in ("healthcare", "amenity"):
        value = tags.get(key)
        if isinstance(value, str):
            normalized = value.strip().lower().replace("-", "_").replace(" ", "_")
            mapping = {
                "doctors": "doctor",
                "health_post": "health_post",
                "health_centre": "health_centre",
                "hospital": "hospital",
                "clinic": "clinic",
                "doctor": "doctor",
            }
            if normalized in mapping:
                return mapping[normalized]
    return "unknown"


def extract_healthcare_facilities(
    pbf_path: str | Path,
    boundary: gpd.GeoDataFrame,
    study_area_id: str,
) -> gpd.GeoDataFrame:
    """Extract point and polygon healthcare facilities inside a buffer."""

    osm = OSM(str(pbf_path), bounding_box=tuple(boundary.total_bounds))
    frame = osm.get_pois(
        custom_filter={
            "amenity": [
                "hospital",
                "clinic",
                "doctors",
                "health_post",
            ],
            "healthcare": [
                "hospital",
                "clinic",
                "doctor",
                "health_centre",
                "health_post",
            ],
        },
    )
    if frame is None or frame.empty:
        frame = gpd.GeoDataFrame(
            columns=["id", "name", "geometry"],
            geometry="geometry",
            crs="EPSG:4326",
        )
    frame = frame.to_crs("EPSG:4326")
    frame = frame[frame.geometry.notna() & frame.geometry.is_valid].copy()
    if not frame.empty:
        frame = frame.clip(boundary)

    rows: list[dict[str, object]] = []
    geometries: list[object] = []
    for index, row in frame.iterrows():
        geometry = row.geometry
        if geometry is None or geometry.is_empty:
            continue
        representative = (
            geometry.centroid
            if geometry.geom_type not in {"Point", "MultiPoint"}
            else geometry
        )
        tags = {
            str(column): row[column]
            for column in frame.columns
            if column not in {"geometry", "index"}
            and row[column] is not None
        }
        osmid = str(row.get("osmid", row.get("id", index)))
        centroid = (
            representative.centroid
            if hasattr(representative, "centroid")
            else representative
        )
        rows.append({
            "facility_id": f"osm-{osmid}",
            "study_area_id": study_area_id,
            "name": str(row.get("name")) if row.get("name") is not None else None,
            "facility_type": normalize_facility_category(tags),
            "latitude": float(centroid.y),
            "longitude": float(centroid.x),
            "source": "OpenStreetMap",
            "source_id": osmid,
            "capacity": None,
            "osm_object_type": "polygon" if geometry.geom_type != "Point" else "point",
            "geometry": geometry,
        })
        geometries.append(geometry)

    result = gpd.GeoDataFrame(rows, geometry="geometry", crs="EPSG:4326")
    return deduplicate_facilities(result)


def deduplicate_facilities(frame: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """Deduplicate repeated point/polygon representations conservatively."""

    if frame.empty:
        return frame
    projected = frame.to_crs("EPSG:3857")
    kept_indexes: list[int] = []
    for index, row in projected.iterrows():
        representative = row.geometry.centroid
        duplicate = False
        for kept in kept_indexes:
            kept_row = projected.loc[kept]
            same_source_id = (
                row.get("source_id") is not None
                and row.get("source_id") == kept_row.get("source_id")
            )
            nearby = representative.distance(kept_row.geometry.centroid) <= 25
            if same_source_id or nearby:
                duplicate = True
                break
        if not duplicate:
            kept_indexes.append(index)
    return frame.loc[kept_indexes].copy()


def parse_osm_oneway(value: object) -> tuple[bool, bool]:
    """Return (is_oneway, reverse_direction) from a Pyrosm value."""

    if isinstance(value, str):
        normalized = value.strip().lower()
        return normalized in {"yes", "true", "1", "-1"}, normalized == "-1"
    if value == -1:
        return True, True
    return bool(value), False


def extract_driving_network(
    pbf_path: str | Path,
    boundary: gpd.GeoDataFrame,
    travel_mode: str = "driving",
) -> nx.MultiDiGraph:
    """Extract a real directed OSM network through Pyrosm."""

    osm = OSM(str(pbf_path), bounding_box=tuple(boundary.total_bounds))
    network_kind = "driving" if travel_mode in {"driving", "all"} else travel_mode
    if network_kind not in {"driving", "walking", "cycling"}:
        raise ValueError("unsupported travel mode")
    nodes, edges = osm.get_network(
        network_type=network_kind,
        nodes=True,
    )
    graph = nx.MultiDiGraph()
    graph.graph["crs"] = "EPSG:4326"
    for row in nodes.itertuples():
        node_id = getattr(row, "node_id", getattr(row, "id", None))
        if node_id is None:
            continue
        graph.add_node(str(node_id), x=float(row.lon), y=float(row.lat))

    for row in edges.to_dict("records"):
        source = row.get("u") or row.get("from") or row.get("source")
        target = row.get("v") or row.get("to") or row.get("target")
        if source is None or target is None:
            continue
        oneway, reverse = parse_osm_oneway(row.get("oneway", False))
        geometry = row.get("geometry")
        if hasattr(geometry, "wkt"):
            geometry = geometry.wkt
        length_m = float(row.get("length", 0) or 0)
        road_type = str(row.get("highway", "unknown"))
        maxspeed = row.get("maxspeed")
        speed_source = "recorded" if maxspeed is not None else "unknown"
        speed_kmh = None
        if maxspeed is not None:
            try:
                speed_kmh = float(str(maxspeed).split()[0])
            except (TypeError, ValueError):
                speed_kmh = None
                speed_source = "unknown"
        edge_data = {
            "length_m": length_m,
            "road_type": road_type,
            "speed_kmh": speed_kmh,
            "speed_source": speed_source,
            "geometry": geometry,
            "access": str(row.get("access", "")) or "unknown",
            "oneway": bool(oneway),
        }
        if reverse:
            graph.add_edge(str(target), str(source), **edge_data)
        else:
            graph.add_edge(str(source), str(target), **edge_data)
            if oneway is False:
                graph.add_edge(str(target), str(source), **edge_data)
    return graph
