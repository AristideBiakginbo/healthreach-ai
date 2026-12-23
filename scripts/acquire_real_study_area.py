"""Acquire a bounded real study area with explicit provider operations."""

import argparse
import hashlib
import json
from pathlib import Path
from typing import cast

import geopandas as gpd
import numpy as np
import rasterio

from app.data_engineering.catalog import save_catalog_records, save_study_area
from app.data_engineering.providers.boundaries import fetch_geoboundaries
from app.data_engineering.providers.population import fetch_worldpop_raster
from app.data_engineering.schemas import (
    DataClassification,
    DatasetCatalogRecord,
    DatasetStatus,
    ValidationStatus,
)
from app.data_engineering.storage import study_area_directory
from app.data_engineering.validation import road_connectivity
from app.domain.study_area import DataAvailability, StudyArea


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Acquire one bounded real HealthReach study area.",
    )
    parser.add_argument("--study-area-id", required=True)
    parser.add_argument("--country-code", required=True, help="ISO alpha-2 code")
    parser.add_argument("--iso3", required=True)
    parser.add_argument("--country-name", required=True)
    parser.add_argument("--administrative-area", required=True)
    parser.add_argument("--administrative-level", type=int, required=True)
    parser.add_argument("--population-year", type=int, default=2025)
    parser.add_argument("--population-resolution", choices=("100m", "1km"), default="1km")
    parser.add_argument("--travel-mode", default="driving")
    parser.add_argument("--boundary-buffer-meters", type=float, default=2000)
    parser.add_argument("--timezone", default="UTC")
    parser.add_argument("--currency", default=None)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    raw_dir = Path("data") / "raw" / args.study_area_id
    raw_dir.mkdir(parents=True, exist_ok=True)
    processed = study_area_directory(args.study_area_id)

    metadata, downloaded = fetch_geoboundaries(
        args.country_code,
        args.administrative_level,
        raw_dir / "administrative.geojson",
    )
    national = gpd.read_file(downloaded)
    name_column = "shapeName"
    if name_column not in national.columns:
        raise RuntimeError("Downloaded boundary lacks shapeName")
    matches = national[
        national[name_column].str.contains(
            args.administrative_area,
            case=False,
            na=False,
        )
    ]
    if len(matches) != 1:
        raise RuntimeError(
            f"Administrative area selection returned {len(matches)} matches"
        )
    boundary = matches.to_crs("EPSG:4326")
    boundary_path = processed / "administrative.geojson"
    boundary.to_file(boundary_path, driver="GeoJSON")
    boundary_geometry = boundary.geometry.union_all()

    raster_path = processed / "population.tif"
    raster_metadata = fetch_worldpop_raster(
        boundary_geometry,
        raster_path,
        args.population_year,
        args.population_resolution,
    )
    population_total = 0.0
    with rasterio.open(raster_path) as raster:
        data = raster.read(1, masked=True)
        population_total = round(float(np.ma.sum(data)), 2)
        if population_total < 0:
            raise RuntimeError("Population raster produced a negative total")
        if np.ma.is_masked(data) is False and float(np.ma.min(data)) < 0:
            raise RuntimeError("Population raster contains negative values")

    import osmnx as ox
    from pyproj import Transformer
    from shapely.ops import transform

    centroid = boundary_geometry.centroid
    utm_epsg = (32600 if centroid.y >= 0 else 32700) + int(
        (centroid.x + 180) // 6
    ) + 1
    projected = Transformer.from_crs(
        "EPSG:4326",
        f"EPSG:{utm_epsg}",
        always_xy=True,
    )
    geographic = Transformer.from_crs(
        f"EPSG:{utm_epsg}",
        "EPSG:4326",
        always_xy=True,
    )
    buffered_geometry = transform(
        geographic.transform,
        transform(projected.transform, boundary_geometry).buffer(
            args.boundary_buffer_meters
        ),
    )

    tags: dict[str, bool | str | list[str]] = {
        "amenity": ["hospital", "clinic", "doctors", "health_post"],
        "healthcare": [
            "hospital",
            "clinic",
            "doctor",
            "health_centre",
            "health_post",
        ],
    }
    facilities = ox.features_from_polygon(buffered_geometry, tags).reset_index()
    facilities = facilities.to_crs("EPSG:4326")
    facilities["study_area_id"] = args.study_area_id
    facilities["source"] = "OpenStreetMap"
    facilities_path = processed / "facilities.geojson"
    facilities.to_file(facilities_path, driver="GeoJSON")

    roads = ox.graph_from_polygon(
        buffered_geometry,
        network_type=args.travel_mode,
        simplify=True,
        retain_all=True,
        truncate_by_edge=True,
    )
    roads = ox.project_graph(roads)
    roads.graph["crs"] = str(roads.graph["crs"])
    roads_path = processed / "roads.graphml"
    ox.save_graphml(roads, filepath=roads_path)

    bounds = boundary.total_bounds
    study_area = StudyArea(
        study_area_id=args.study_area_id,
        country_name=args.country_name,
        iso_country_code=args.country_code,
        administrative_region=args.administrative_area,
        administrative_level=args.administrative_level,
        geographic_boundary_reference=str(metadata["boundaryID"]),
        geographic_bounds={
            "west": float(bounds[0]),
            "south": float(bounds[1]),
            "east": float(bounds[2]),
            "north": float(bounds[3]),
        },
        projected_crs=f"EPSG:{utm_epsg}",
        population_reference_year=args.population_year,
        dataset_references=("geoboundaries-administrative", "worldpop-population", "osm"),
        travel_mode=args.travel_mode,
        timezone=args.timezone,
        currency=args.currency,
        data_availability=DataAvailability.DATA_AVAILABLE,
    )
    save_study_area(study_area)

    timestamp = __import__("datetime").datetime.now(__import__("datetime").UTC).isoformat()
    records: list[DatasetCatalogRecord] = []
    for kind, name, path, count in (
        (
            "administrative",
            "Real administrative boundary",
            boundary_path,
            len(boundary),
        ),
        (
            "population",
            "Real WorldPop population raster",
            raster_path,
            cast(int, raster_metadata["width"]) * cast(int, raster_metadata["height"]),
        ),
        (
            "facilities",
            "OpenStreetMap healthcare facilities",
            facilities_path,
            len(facilities),
        ),
    ):
        checksum = hashlib.sha256(path.read_bytes()).hexdigest()
        records.append(DatasetCatalogRecord(
            dataset_id=f"{args.study_area_id}-{kind}",
            study_area_id=args.study_area_id,
            dataset_name=name,
            source_organization={
                "administrative": str(metadata["boundarySource"]),
                "population": "WorldPop",
                "facilities": "OpenStreetMap",
            }[kind],
            source_url={
                "administrative": str(metadata["gjDownloadURL"]),
                "population": "https://api.worldpop.org/v3/raster",
                "facilities": "https://www.openstreetmap.org/",
            }[kind],
            license_status={
                "administrative": str(metadata["boundaryLicense"]),
                "population": "CC BY 4.0",
                "facilities": "Open Database License",
            }[kind],
            reference_year=args.population_year if kind == "population" else None,
            geographic_coverage=args.administrative_area,
            download_timestamp=timestamp,
            file_checksum=f"sha256:{checksum}",
            data_format=path.suffix.removeprefix(".").upper(),
            crs="EPSG:4326",
            record_count=count,
            classification=DataClassification.REAL,
            availability_status=DatasetStatus.DOWNLOADED,
            validation_status=ValidationStatus.NOT_ASSESSED,
            known_limitations=(
                "WorldPop is modeled population, not census or exact people.",
                "OSM facility and road completeness is not confirmed.",
            ),
        ))

    road_count = roads.number_of_edges()
    road_checksum = hashlib.sha256(roads_path.read_bytes()).hexdigest()
    records.append(DatasetCatalogRecord(
        dataset_id=f"{args.study_area_id}-roads",
        study_area_id=args.study_area_id,
        dataset_name="OpenStreetMap driving network",
        source_organization="OpenStreetMap",
        source_url="https://www.openstreetmap.org/",
        license_status="Open Database License",
        download_timestamp=timestamp,
        file_checksum=f"sha256:{road_checksum}",
        data_format="GraphML",
        crs=str(roads.graph["crs"]),
        record_count=road_count,
        classification=DataClassification.REAL,
        availability_status=DatasetStatus.DOWNLOADED,
        validation_status=ValidationStatus.NOT_ASSESSED,
        known_limitations=("OSM road coverage and completeness are not guaranteed.",),
    ))
    save_catalog_records(records)

    quality = {
        "study_area_id": args.study_area_id,
        "population": {
            "reference_year": args.population_year,
            "resolution": args.population_resolution,
            "total": population_total,
            "crs": raster_metadata["crs"],
            "bytes": raster_metadata["bytes"],
        },
        "facilities": {"record_count": len(facilities)},
        "roads": {
            "node_count": roads.number_of_nodes(),
            "edge_count": road_count,
            **road_connectivity(roads),
        },
    }
    (processed / "quality.json").write_text(
        json.dumps(quality, indent=2),
        encoding="utf-8",
    )
    print(json.dumps({**quality, "study_area": study_area.model_dump(mode="json")}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
