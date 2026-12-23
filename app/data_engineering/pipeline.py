"""Offline synthetic pipeline and reusable end-to-end orchestration."""

import hashlib
import json
from datetime import UTC, datetime

import geopandas as gpd
import networkx as nx
from shapely.geometry import Point, Polygon

from app.data_engineering.catalog import save_catalog_records, save_study_area
from app.data_engineering.schemas import (
    DataClassification,
    DatasetCatalogRecord,
    DatasetStatus,
    QualityReport,
    ValidationStatus,
)
from app.data_engineering.storage import study_area_directory
from app.data_engineering.validation import (
    duplicate_count,
    missing_value_counts,
    projected_crs_from_bounds,
    road_connectivity,
    validate_coordinates,
    validate_population,
)
from app.domain.study_area import DataAvailability, StudyArea


def run_synthetic_pipeline(
    seed: int = 2026,
    study_area_id: str = "synthetic-global-demo",
) -> dict[str, object]:
    """Create clearly fictional datasets and catalog them locally."""

    if seed != 2026:
        import random

        random.seed(seed)

    study_area = StudyArea(
        study_area_id=study_area_id,
        country_name="Fictional international test geography",
        iso_country_code="JP",
        administrative_region="Synthetic test region",
        administrative_level=1,
        geographic_bounds={
            "west": 139.60,
            "south": 35.60,
            "east": 139.80,
            "north": 35.80,
        },
        projected_crs=projected_crs_from_bounds(139.60, 35.60, 139.80, 35.80),
        population_reference_year=2026,
        travel_mode="driving",
        accessibility_thresholds_minutes=(15, 30, 45, 60, 90, 120),
        timezone="UTC",
        currency="JPY",
        data_availability=DataAvailability.DATA_AVAILABLE,
    )
    save_study_area(study_area)

    directory = study_area_directory(study_area_id)
    bounds = study_area.geographic_bounds
    assert bounds is not None
    projected_crs = study_area.projected_crs
    assert projected_crs is not None

    boundary = gpd.GeoDataFrame(
        [{
            "area_id": "SYN-AREA-001",
            "area_name": "Fictional synthetic boundary",
            "admin_level": 1,
            "country_code": "JP",
        }],
        geometry=[Polygon([
            (bounds.west, bounds.south),
            (bounds.east, bounds.south),
            (bounds.east, bounds.north),
            (bounds.west, bounds.north),
        ])],
        crs="EPSG:4326",
    )

    population_rows: list[dict[str, float | int | str]] = []
    west_step = (bounds.east - bounds.west) / 4
    south_step = (bounds.north - bounds.south) / 4
    population_values = (
        110, 125, 95, 140,
        80, 160, 175, 120,
        130, 145, 100, 155,
        90, 115, 135, 170,
    )
    for row in range(4):
        for column in range(4):
            longitude = bounds.west + (column + 0.5) * west_step
            latitude = bounds.south + (row + 0.5) * south_step
            index = row * 4 + column
            population_rows.append({
                "cell_id": f"SYN-CELL-{index + 1:03d}",
                "study_area_id": study_area_id,
                "population": population_values[index],
                "latitude": latitude,
                "longitude": longitude,
                "reference_year": 2026,
            })
    population = gpd.GeoDataFrame(
        population_rows,
        geometry=[
            Point(float(row["longitude"]), float(row["latitude"]))
            for row in population_rows
        ],
        crs="EPSG:4326",
    )

    facility_rows = []
    for index in range(12):
        row = index // 4
        column = index % 4
        longitude = bounds.west + (column + 0.5) * west_step
        latitude = bounds.south + (row + 0.5) * south_step
        facility_rows.append({
            "facility_id": f"SYN-FACILITY-{index + 1:03d}",
            "study_area_id": study_area_id,
            "name": f"Fictional facility {index + 1}",
            "facility_type": "synthetic_clinic",
            "latitude": latitude,
            "longitude": longitude,
            "source": "Synthetic generator",
            "source_id": f"fictional-{index + 1}",
            "capacity": None,
        })
    facilities = gpd.GeoDataFrame(
        facility_rows,
        geometry=[Point(row["longitude"], row["latitude"]) for row in facility_rows],
        crs="EPSG:4326",
    )

    settlements = gpd.GeoDataFrame(
        [{
            "settlement_id": f"SYN-SETTLEMENT-{index:03d}",
            "study_area_id": study_area_id,
            "name": f"Fictional settlement {index}",
        } for index in range(1, 17)],
        geometry=[
            Point(float(row["longitude"]), float(row["latitude"]))
            for row in population_rows
        ],
        crs="EPSG:4326",
    )

    graph = nx.MultiDiGraph()
    graph.graph["crs"] = "EPSG:4326"
    grid_nodes: dict[tuple[int, int], str] = {}
    for row in range(5):
        for column in range(5):
            longitude = bounds.west + (column / 4) * (bounds.east - bounds.west)
            latitude = bounds.south + (row / 4) * (bounds.north - bounds.south)
            node_id = f"SYN-NODE-{row}-{column}"
            grid_nodes[(row, column)] = node_id
            graph.add_node(node_id, x=longitude, y=latitude)
    edge_count = 0
    for row in range(5):
        for column in range(5):
            if column < 4:
                source = grid_nodes[(row, column)]
                target = grid_nodes[(row, column + 1)]
                edge_count += 1
                graph.add_edge(
                    source,
                    target,
                    key=0,
                    edge_id=f"SYN-EDGE-{edge_count:03d}",
                    length_m=500.0,
                    road_type="synthetic_local",
                    speed_source="unknown",
                )
            if row < 4:
                source = grid_nodes[(row, column)]
                target = grid_nodes[(row + 1, column)]
                edge_count += 1
                graph.add_edge(
                    source,
                    target,
                    key=0,
                    edge_id=f"SYN-EDGE-{edge_count:03d}",
                    length_m=500.0,
                    road_type="synthetic_local",
                    speed_source="unknown",
                )

    boundary_path = directory / "administrative.geojson"
    population_path = directory / "population.geojson"
    facilities_path = directory / "facilities.geojson"
    settlements_path = directory / "settlements.geojson"
    roads_path = directory / "roads.graphml"
    boundary.to_file(boundary_path, driver="GeoJSON")
    population.to_file(population_path, driver="GeoJSON")
    facilities.to_file(facilities_path, driver="GeoJSON")
    settlements.to_file(settlements_path, driver="GeoJSON")
    nx.write_graphml(graph, roads_path)

    timestamp = datetime.now(UTC).isoformat()
    definitions = (
        ("administrative", "Synthetic administrative boundary", boundary_path, boundary),
        ("population", "Synthetic population cells", population_path, population),
        ("facilities", "Synthetic healthcare facilities", facilities_path, facilities),
        ("settlements", "Synthetic settlements", settlements_path, settlements),
    )
    records: list[DatasetCatalogRecord] = []
    quality_reports: dict[str, QualityReport] = {}
    for dataset_kind, name, path, frame in definitions:
        coordinate_errors, geometry_errors = validate_coordinates(
            frame,
            longitude_column="longitude" if "longitude" in frame.columns else "x",
            latitude_column="latitude" if "latitude" in frame.columns else "y",
        )
        if dataset_kind == "population":
            validate_population(frame)
            population_total = float(frame["population"].sum())
        else:
            population_total = None
        checksum = hashlib.sha256(path.read_bytes()).hexdigest()
        dataset_id = f"{study_area_id}-{dataset_kind}"
        records.append(DatasetCatalogRecord(
            dataset_id=dataset_id,
            study_area_id=study_area_id,
            dataset_name=name,
            source_organization="HealthReach synthetic generator",
            source_url=None,
            license_status="Fictional demonstration data",
            reference_year=2026,
            geographic_coverage="Synthetic bounded test area only",
            download_timestamp=timestamp,
            file_checksum=f"sha256:{checksum}",
            data_format=path.suffix.removeprefix("."),
            crs="EPSG:4326",
            record_count=len(frame),
            classification=DataClassification.SYNTHETIC,
            availability_status=DatasetStatus.VALIDATED,
            validation_status=ValidationStatus.VALIDATED,
            known_limitations=("Deterministic synthetic data; not suitable for real planning.",),
        ))
        quality_reports[dataset_id] = QualityReport(
            dataset_id=dataset_id,
            study_area_id=study_area_id,
            record_count=len(frame),
            missing_value_counts=missing_value_counts(frame),
            duplicate_count=duplicate_count(
                str(value)
                for value in frame.iloc[:, 0].tolist()
            ),
            invalid_geometry_count=len(geometry_errors),
            geographic_bounds=(
                bounds.west,
                bounds.south,
                bounds.east,
                bounds.north,
            ),
            crs="EPSG:4326",
            population_total=population_total,
            road_connectivity={},
            source_freshness=timestamp,
            known_limitations=("Synthetic data; internal validity only.",),
            readiness_status="ready",
        )

    road_checksum = hashlib.sha256(roads_path.read_bytes()).hexdigest()
    road_dataset_id = f"{study_area_id}-roads"
    records.append(DatasetCatalogRecord(
        dataset_id=road_dataset_id,
        study_area_id=study_area_id,
        dataset_name="Synthetic road network",
        source_organization="HealthReach synthetic generator",
        license_status="Fictional demonstration data",
        download_timestamp=timestamp,
        file_checksum=f"sha256:{road_checksum}",
        data_format="GraphML",
        crs="EPSG:4326",
        record_count=graph.number_of_edges(),
        classification=DataClassification.SYNTHETIC,
        availability_status=DatasetStatus.VALIDATED,
        validation_status=ValidationStatus.VALIDATED,
        known_limitations=("Deterministic synthetic road graph; not a real road network.",),
    ))
    quality_reports[road_dataset_id] = QualityReport(
        dataset_id=road_dataset_id,
        study_area_id=study_area_id,
        record_count=graph.number_of_edges(),
        missing_value_counts={},
        duplicate_count=0,
        invalid_geometry_count=0,
        geographic_bounds=(bounds.west, bounds.south, bounds.east, bounds.north),
        crs="EPSG:4326",
        population_total=None,
        road_connectivity=road_connectivity(graph),
        source_freshness=timestamp,
        known_limitations=("Synthetic graph; no measured road speeds or real connectivity.",),
        readiness_status="ready",
    )

    save_catalog_records(records)
    quality_path = directory / "quality.json"
    quality_path.write_text(
        json.dumps(
            {key: value.model_dump(mode="json") for key, value in quality_reports.items()},
            indent=2,
        ),
        encoding="utf-8",
    )
    return {
        "study_area_id": study_area_id,
        "projected_crs": projected_crs,
        "dataset_count": len(records),
        "population_total": sum(
            float(row["population"])
            for row in population_rows
        ),
        "quality_report": str(quality_path),
    }
