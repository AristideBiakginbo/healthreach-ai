"""Complete the real Azilal pipeline from existing boundary/raster and local PBF."""

import argparse
import json
import shutil
import time
from datetime import UTC, datetime
from pathlib import Path

import geopandas as gpd
import networkx as nx
import numpy as np
import rasterio
from pyproj import Transformer
from shapely.ops import transform

from app.data_engineering.catalog import save_catalog_records, save_study_area
from app.data_engineering.providers.pbf import (
    extract_driving_network,
    extract_healthcare_facilities,
    sha256_file,
    validate_pbf,
)
from app.data_engineering.schemas import (
    DataClassification,
    DatasetCatalogRecord,
    DatasetStatus,
    ValidationStatus,
)
from app.data_engineering.storage import study_area_directory
from app.data_engineering.validation import road_connectivity
from app.domain.study_area import DataAvailability, StudyArea
from app.geospatial.network import validate_graph_crs


def checksum(path: Path) -> str:
    return f"sha256:{sha256_file(path)}"


def read_existing_road_graph(
    path: Path,
    declared_crs: str | None = None,
) -> nx.MultiDiGraph:
    """Read an existing GraphML road graph without changing its CRS or edges."""

    graph = nx.read_graphml(path, node_type=str, force_multigraph=True)
    if not graph.is_directed() or not isinstance(graph, nx.MultiDiGraph):
        raise ValueError("Existing road graph must be a directed MultiDiGraph")
    validate_graph_crs(graph, declared_crs)
    return graph


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Complete a real study area with local OSM PBF data.",
    )
    parser.add_argument("--study-area-id", default="morocco-azilal")
    parser.add_argument("--boundary", default="data/raw/azilal.geojson")
    parser.add_argument("--population-raster", default="data/raw/azilal_pop_2025_1km.tif")
    parser.add_argument(
        "--pbf",
        default="data/raw/osm/morocco-latest.osm.pbf",
    )
    parser.add_argument("--boundary-buffer-meters", type=float, default=10000)
    parser.add_argument(
        "--travel-mode",
        choices=("driving", "cycling", "walking"),
        default="driving",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    boundary_path = Path(args.boundary).resolve()
    raster_path = Path(args.population_raster).resolve()
    pbf_path = Path(args.pbf).resolve()
    for required in (boundary_path, raster_path, pbf_path):
        if not required.is_file():
            raise FileNotFoundError(f"Required local dataset missing: {required}")

    boundary = gpd.read_file(boundary_path).to_crs("EPSG:4326")
    if len(boundary) != 1:
        raise RuntimeError("Real pipeline requires exactly one selected boundary")
    if (~boundary.geometry.is_valid).any():
        raise RuntimeError("Administrative boundary contains invalid geometry")
    boundary_geometry = boundary.geometry.union_all()
    if boundary_geometry.is_empty:
        raise RuntimeError("Administrative boundary is empty")

    with rasterio.open(raster_path) as raster:
        if raster.crs is None or raster.crs.to_epsg() != 4326:
            raise RuntimeError("Population raster must use EPSG:4326")
        if raster.count != 1:
            raise RuntimeError("Population raster must contain one band")
        values = raster.read(1, masked=True)
        population_total = round(float(np.ma.sum(values)), 2)
        populated = np.asarray(values.compressed())
        if populated.size and (populated < 0).any():
            raise RuntimeError("Population raster contains negative values")
        population_metadata = {
            "width": raster.width,
            "height": raster.height,
            "resolution": list(raster.res),
            "nodata": raster.nodata,
            "dtype": raster.dtypes[0],
            "population_total": population_total,
        }

    pbf_metadata = validate_pbf(pbf_path)

    centroid = boundary_geometry.centroid
    utm_epsg = (32600 if centroid.y >= 0 else 32700) + int(
        (centroid.x + 180) // 6
    ) + 1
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
    buffered_geometry = transform(
        to_geographic.transform,
        transform(to_projected.transform, boundary_geometry).buffer(
            args.boundary_buffer_meters
        ),
    )
    buffered = gpd.GeoDataFrame(
        geometry=[buffered_geometry],
        crs="EPSG:4326",
    )

    started = time.monotonic()
    extracted_facilities = pbf_path.parent / "azilal_facilities.geojson"
    if extracted_facilities.is_file():
        facilities = gpd.read_file(extracted_facilities).to_crs("EPSG:4326")
        if "facility_id" not in facilities.columns:
            raise RuntimeError("Cached facility extraction lacks facility_id")
        facilities["study_area_id"] = args.study_area_id
    else:
        facilities = extract_healthcare_facilities(
            pbf_path,
            buffered,
            args.study_area_id,
        )
    if facilities.empty:
        raise RuntimeError("No healthcare facilities were extracted")
    if (~facilities.geometry.is_valid).any():
        raise RuntimeError("Extracted facilities contain invalid geometry")

    extracted_roads = pbf_path.parent / "azilal_roads.graphml"
    if extracted_roads.is_file():
        graph = read_existing_road_graph(extracted_roads)
    else:
        graph = extract_driving_network(
            pbf_path,
            buffered,
            args.travel_mode,
        )
    if graph.number_of_nodes() == 0 or graph.number_of_edges() == 0:
        raise RuntimeError("Extracted road graph is empty")
    road_graph_crs = validate_graph_crs(graph).to_string()
    elapsed_seconds = round(time.monotonic() - started, 2)

    processed = study_area_directory(args.study_area_id)
    boundary_output = processed / "administrative.geojson"
    raster_output = processed / "population.tif"
    facilities_output = processed / "facilities.geojson"
    roads_output = processed / "roads.graphml"
    boundary.to_file(boundary_output, driver="GeoJSON")
    shutil.copy2(raster_path, raster_output)
    facilities.to_file(facilities_output, driver="GeoJSON")
    nx.write_graphml(graph, roads_output)

    reloaded = nx.read_graphml(
        roads_output,
        node_type=str,
        force_multigraph=True,
    )
    if reloaded.number_of_nodes() == 0 or reloaded.number_of_edges() == 0:
        raise RuntimeError("Serialized road graph failed reload validation")
    road_graph_crs = validate_graph_crs(
        reloaded,
        declared_crs=road_graph_crs,
    ).to_string()
    shortest_path_nodes: list[str] | None = None
    node_pairs = list(reloaded.edges(keys=True))
    if node_pairs:
        source, target, _ = node_pairs[0]
        try:
            shortest_path_nodes = nx.shortest_path(
                reloaded,
                source=str(source),
                target=str(target),
                weight="length_m",
            )
        except (nx.NetworkXNoPath, nx.NodeNotFound):
            shortest_path_nodes = None

    facility_categories = {
        str(category): int(count)
        for category, count in facilities["facility_type"].value_counts().items()
    }
    connectivity = road_connectivity(reloaded)
    quality = {
        "dataset_count": 4,
        "study_area_id": args.study_area_id,
        "boundary": {
            "record_count": len(boundary),
            "invalid_geometry_count": int((~boundary.geometry.is_valid).sum()),
            "crs": "EPSG:4326",
            "geographic_bounds": [float(value) for value in boundary.total_bounds],
        },
        "population": population_metadata,
        "facilities": {
            "record_count": len(facilities),
            "categories": facility_categories,
            "missing_names": int(facilities["name"].isna().sum()),
            "invalid_geometry_count": int((~facilities.geometry.is_valid).sum()),
        },
        "roads": {
            "node_count": reloaded.number_of_nodes(),
            "edge_count": reloaded.number_of_edges(),
            **connectivity,
            "graph_reload": "passed",
            "routing_smoke_test": "passed" if shortest_path_nodes else "no_path",
            "extraction_seconds": elapsed_seconds,
        },
        "pbf": {
            "size_bytes": pbf_metadata["size_bytes"],
            "sha256": pbf_metadata["sha256"],
            "verified_at": pbf_metadata["verified_at"],
            "source_url": "https://download.geofabrik.de/africa/morocco-latest.osm.pbf",
            "license": "OpenStreetMap Open Database License 1.0",
        },
        "readiness_status": "ready",
    }
    (processed / "quality.json").write_text(
        json.dumps(quality, indent=2),
        encoding="utf-8",
    )

    bounds = boundary.total_bounds
    study_area = StudyArea(
        study_area_id=args.study_area_id,
        country_name="Morocco",
        iso_country_code="MA",
        administrative_region="Azilal",
        administrative_level=2,
        geographic_boundary_reference="MAR-ADM2-96644757",
        geographic_bounds={
            "west": float(bounds[0]),
            "south": float(bounds[1]),
            "east": float(bounds[2]),
            "north": float(bounds[3]),
        },
        projected_crs=f"EPSG:{utm_epsg}",
        population_reference_year=2025,
        dataset_references=(
            "geoboundaries-mar-adm2",
            "worldpop-2025-1km",
            "geofabrik-morocco-osm",
        ),
        travel_mode=args.travel_mode,
        timezone="Africa/Casablanca",
        currency="MAD",
        data_availability=DataAvailability.VALIDATED,
    )
    timestamp = datetime.now(UTC).isoformat()
    records: list[DatasetCatalogRecord] = []
    for kind, name, path, source, source_url, license_status, count in (
        (
            "administrative",
            "Real administrative boundary",
            boundary_output,
            "geoBoundaries",
            "https://www.geoboundaries.org/api/current/gbOpen/MAR/ADM2/",
            "Open Data Commons Open Database License 1.0",
            len(boundary),
        ),
        (
            "population",
            "WorldPop 2025 population raster",
            raster_output,
            "WorldPop",
            "https://api.worldpop.org/v3/raster",
            "CC BY 4.0",
            population_metadata["width"] * population_metadata["height"],
        ),
        (
            "facilities",
            "OpenStreetMap healthcare facilities",
            facilities_output,
            "OpenStreetMap",
            "https://www.openstreetmap.org/",
            "Open Database License",
            len(facilities),
        ),
        (
            "roads",
            "OpenStreetMap driving network",
            roads_output,
            "OpenStreetMap",
            "https://www.openstreetmap.org/",
            "Open Database License",
            reloaded.number_of_edges(),
        ),
    ):
        records.append(DatasetCatalogRecord(
            dataset_id=f"{args.study_area_id}-{kind}",
            study_area_id=args.study_area_id,
            dataset_name=name,
            source_organization=source,
            source_url=source_url,
            license_status=license_status,
            reference_year=2025 if kind == "population" else None,
            geographic_coverage="Province d'Azilal, Morocco",
            download_timestamp=timestamp,
            file_checksum=checksum(path),
            data_format=path.suffix.removeprefix(".").upper(),
            crs=road_graph_crs if kind == "roads" else "EPSG:4326",
            record_count=count,
            classification=DataClassification.REAL,
            availability_status=DatasetStatus.VALIDATED,
            validation_status=ValidationStatus.VALIDATED,
            known_limitations=(
                "WorldPop values are modeled estimates.",
                "OSM coverage is community-maintained and may be incomplete.",
                "OSM roads are suitable for graph-integrity checks, "
                "not complete routing authority.",
            ),
        ))
    save_study_area(study_area)
    save_catalog_records(records)
    print(json.dumps(quality, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
