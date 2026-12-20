"""Study-area accessibility orchestration."""

import hashlib
import json
import math
import os
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path
from time import perf_counter
from typing import cast

import geopandas as gpd
from pyproj import Transformer

from app.data_engineering.catalog import list_catalog, list_study_areas
from app.geospatial.accessibility import compute_accessibility, coverage_summary
from app.geospatial.network import apply_travel_times, load_graph
from app.geospatial.population import (
    inspect_population_raster,
    raster_to_population_cells,
)
from app.geospatial.schemas import (
    AccessibilityResult,
    PopulationDemandCell,
    ReachabilityStatus,
    SnappingRecord,
)
from app.geospatial.snapping import snap_points


def dataset_fingerprint(directory: str | Path) -> str:
    """Hash required source datasets so cached analyses invalidate safely."""

    digest = hashlib.sha256()
    for name, checksum in source_checksums(directory).items():
        digest.update(name.encode("utf-8"))
        digest.update(checksum.encode("ascii"))
    return digest.hexdigest()


def source_checksums(directory: str | Path) -> dict[str, str]:
    """Return streaming checksums for every present source artifact."""

    checksums: dict[str, str] = {}
    base = Path(directory)
    for name in (
        "administrative.geojson",
        "population.tif",
        "population.geojson",
        "facilities.geojson",
        "roads.graphml",
    ):
        path = base / name
        if path.is_file():
            file_digest = hashlib.sha256()
            with path.open("rb") as source:
                for chunk in iter(lambda: source.read(1024 * 1024), b""):
                    file_digest.update(chunk)
            checksums[name] = file_digest.hexdigest()
    return checksums


def accessibility_outputs_are_current(directory: str | Path) -> bool | None:
    """Compare persisted analysis provenance to current sources; None is legacy."""

    metadata_path = Path(directory) / "accessibility-analysis.json"
    if not metadata_path.is_file():
        return None
    try:
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    if not isinstance(metadata, dict):
        return False
    saved_checksums = metadata.get("dataset_checksums")
    return isinstance(saved_checksums, dict) and saved_checksums == source_checksums(
        directory
    )


def run_accessibility(
    study_area_id: str,
    study_area_directory: str | Path,
    threshold_minutes: tuple[int, ...] = (15, 30, 45, 60, 90, 120),
    facility_types: tuple[str, ...] = (),
    maximum_population_snap_m: float = 5000.0,
    maximum_facility_snap_m: float = 5000.0,
    connector_speed_mps: float = 1.4,
) -> dict[str, object]:
    """Run analysis with bounded caching and threshold-independent reuse."""

    fingerprint = dataset_fingerprint(study_area_directory)
    core = _run_accessibility_cached(
        study_area_id,
        str(study_area_directory),
        facility_types,
        maximum_population_snap_m,
        maximum_facility_snap_m,
        connector_speed_mps,
        fingerprint,
    )
    summary = dict(core)
    results = summary.pop("_accessibility_results")
    assert isinstance(results, list)
    cells = summary.pop("_population_cells")
    assert isinstance(cells, list)
    snapping_records = summary.pop("_population_snapping_records")
    assert isinstance(snapping_records, list)
    population_quality = cast(
        dict[str, int | float | str | None],
        summary.pop("_population_quality"),
    )

    total_valid_population = cast(float, summary["total_valid_population"])
    unsnapped_population = cast(float, summary["unsnapped_population"])
    coverage = [
        coverage_summary(
            results,
            total_valid_population,
            threshold,
            unsnapped_population,
        ).model_dump(mode="json")
        for threshold in threshold_minutes
    ]
    summary["coverage"] = coverage

    reachable_times = [
        float(result.total_travel_time_s)
        for result in results
        if isinstance(result, AccessibilityResult)
        and result.total_travel_time_s is not None
        and result.reachability_status == ReachabilityStatus.REACHABLE
    ]
    summary["weighted_travel_time_seconds"] = {
        "sample_count": len(reachable_times),
        "minimum_seconds": min(reachable_times) if reachable_times else None,
        "maximum_seconds": max(reachable_times) if reachable_times else None,
    }
    summary["dataset_fingerprint"] = fingerprint
    directory = Path(study_area_directory)
    checksums = source_checksums(directory)
    parameters = {
        "threshold_minutes": list(threshold_minutes),
        "facility_types": list(facility_types),
        "maximum_population_snap_m": maximum_population_snap_m,
        "maximum_facility_snap_m": maximum_facility_snap_m,
        "connector_speed_mps": connector_speed_mps,
        "travel_mode": "driving",
        "algorithm_version": summary["algorithm_version"],
    }
    analysis_id = hashlib.sha256(
        json.dumps(
            {
                "study_area_id": study_area_id,
                "dataset_checksums": checksums,
                "parameters": parameters,
            },
            sort_keys=True,
        ).encode("utf-8")
    ).hexdigest()[:24]
    created_at = datetime.now(UTC).isoformat()
    summary["analysis_id"] = analysis_id
    summary["created_at"] = created_at
    summary["dataset_checksums"] = checksums
    _persist_accessibility_outputs(
        directory,
        study_area_id,
        analysis_id,
        created_at,
        parameters,
        checksums,
        summary,
        cells,
        results,
        snapping_records,
        population_quality,
    )
    return summary


def _persist_accessibility_outputs(
    directory: Path,
    study_area_id: str,
    analysis_id: str,
    created_at: str,
    parameters: dict[str, object],
    checksums: dict[str, str],
    summary: dict[str, object],
    cells: list[PopulationDemandCell],
    results: list[AccessibilityResult],
    snapping_records: list[SnappingRecord],
    population_quality: dict[str, int | float | str | None],
) -> None:
    """Write reusable cell geometries once and compact analysis provenance."""

    cell_by_id = {cell.cell_id: cell for cell in cells}
    result_by_id = {result.cell_id: result for result in results}
    snap_by_id = {record.source_id: record for record in snapping_records}
    rows: list[dict[str, object]] = []
    for cell_id, cell in cell_by_id.items():
        result = result_by_id.get(cell_id)
        snap = snap_by_id.get(cell_id)
        if result is None or snap is None:
            raise ValueError(f"Accessibility result missing for demand cell {cell_id}")
        rows.append(
            {
                "cell_id": cell_id,
                "study_area_id": study_area_id,
                "analysis_id": analysis_id,
                "population": cell.population,
                "reference_year": cell.reference_year,
                "longitude": cell.longitude,
                "latitude": cell.latitude,
                "road_node": result.road_node,
                "snapping_distance_m": result.snapping_distance_m,
                "snapping_status": snap.status,
                "nearest_facility_id": result.nearest_facility_id,
                "network_travel_time_s": result.network_travel_time_s,
                "connector_travel_time_s": result.connector_travel_time_s,
                "total_travel_time_s": result.total_travel_time_s,
                "reachability_status": result.reachability_status.value,
                "geometry_wkt": cell.geometry_wkt,
            }
        )

    cells_path = directory / "accessibility-cells.parquet"
    cells_temporary = directory / "accessibility-cells.tmp.parquet"
    if rows:
        frame = gpd.GeoDataFrame(
            rows,
            geometry=gpd.GeoSeries.from_wkt(
                [str(row.pop("geometry_wkt")) for row in rows],
                crs="EPSG:4326",
            ),
            crs="EPSG:4326",
        )
        frame.to_parquet(cells_temporary, index=False)
        os.replace(cells_temporary, cells_path)
    else:
        cells_path.unlink(missing_ok=True)

    catalog = list_catalog(study_area_id)
    classifications = sorted({item.classification.value for item in catalog})
    metadata = {
        "analysis_id": analysis_id,
        "study_area_id": study_area_id,
        "created_at": created_at,
        "algorithm_version": parameters["algorithm_version"],
        "dataset_checksums": checksums,
        "parameters": parameters,
        "data_classification": (
            classifications[0] if len(classifications) == 1 else "mixed_or_unknown"
        ),
        "spatial_unit_type": "population_raster_cell",
        "selected_mapped_facility_count": summary["selected_mapped_facility_count"],
        "population_quality": population_quality,
        "administrative_unit_count": _administrative_unit_count(directory),
        "cell_results_path": cells_path.name if rows else None,
        "limitations": cast(list[str], summary["limitations"]),
    }
    metadata_path = directory / "accessibility-analysis.json"
    metadata_temporary = directory / "accessibility-analysis.tmp.json"
    metadata_temporary.write_text(
        json.dumps(metadata, indent=2, allow_nan=False),
        encoding="utf-8",
    )
    os.replace(metadata_temporary, metadata_path)
    summary_path = directory / "accessibility-summary.json"
    summary_temporary = directory / "accessibility-summary.tmp.json"
    summary_temporary.write_text(
        json.dumps(summary, indent=2, allow_nan=False),
        encoding="utf-8",
    )
    os.replace(summary_temporary, summary_path)


def _administrative_unit_count(directory: Path) -> int | None:
    boundary_path = directory / "administrative.geojson"
    if not boundary_path.is_file():
        return None
    return len(gpd.read_file(boundary_path))


@lru_cache(maxsize=8)
def _run_accessibility_cached(
    study_area_id: str,
    study_area_directory: str,
    facility_types: tuple[str, ...],
    maximum_population_snap_m: float,
    maximum_facility_snap_m: float,
    connector_speed_mps: float,
    fingerprint: str,
) -> dict[str, object]:
    """Run a bounded, reversible accessibility analysis."""

    timing: dict[str, float] = {}
    started = perf_counter()
    directory = Path(study_area_directory)
    boundary_path = directory / "administrative.geojson"
    population_path = directory / "population.tif"
    facilities_path = directory / "facilities.geojson"
    graph_path = directory / "roads.graphml"

    graph_started = perf_counter()
    graph = apply_travel_times(load_graph(graph_path))
    timing["graph_load_s"] = perf_counter() - graph_started

    population_started = perf_counter()
    if population_path.is_file():
        study_area = next(
            (item for item in list_study_areas() if item.study_area_id == study_area_id),
            None,
        )
        reference_year = study_area.population_reference_year if study_area is not None else None
        cells, excluded_population = raster_to_population_cells(
            population_path,
            study_area_id,
            boundary_path,
            reference_year,
        )
        population_quality = inspect_population_raster(population_path)
        population_quality["processed_positive_demand_cell_count"] = len(cells)
        population_quality["cell_population_allocation"] = (
            "Source pixel values retained without fractional area weighting."
        )
        population_quality["out_of_area_population"] = excluded_population
    else:
        population_csv = directory / "population.geojson"
        if not population_csv.is_file():
            raise FileNotFoundError("No population raster or population GeoJSON found")
        population_source = gpd.read_file(population_csv)
        if population_source.crs is None:
            raise ValueError("Population GeoJSON is missing CRS")
        population_frame = population_source.to_crs("EPSG:4326")
        boundary_source = gpd.read_file(boundary_path)
        if boundary_source.crs is None:
            raise ValueError("Study-area boundary is missing CRS")
        if boundary_source.empty:
            raise ValueError("Study-area boundary is empty")
        boundary_geometry = (
            boundary_source.to_crs("EPSG:4326").geometry.union_all()
        )
        if boundary_geometry.is_empty or not boundary_geometry.is_valid:
            raise ValueError("Study-area boundary geometry is invalid")
        cells = []
        observed_zero_count = 0
        invalid_population_count = 0
        invalid_geometry_count = 0
        out_of_area_population = 0.0
        out_of_area_cell_count = 0
        seen_cell_ids: set[str] = set()
        for _, row in population_frame.iterrows():
            try:
                population = float(row["population"])
            except (TypeError, ValueError):
                invalid_population_count += 1
                continue
            if not math.isfinite(population) or population < 0:
                invalid_population_count += 1
                continue
            if population == 0:
                observed_zero_count += 1
                continue
            source_geometry = row.geometry
            if (
                source_geometry is None
                or source_geometry.is_empty
                or not source_geometry.is_valid
            ):
                invalid_geometry_count += 1
                continue
            point = source_geometry.representative_point()
            if not boundary_geometry.covers(point):
                out_of_area_population += population
                out_of_area_cell_count += 1
                continue
            source_id = row.get("cell_id")
            cell_id = (
                str(source_id)
                if source_id is not None
                and str(source_id).strip().lower() not in ("", "nan", "<na>")
                else (
                    f"{study_area_id}-pop-{round(point.x, 7):.7f}"
                    f"-{round(point.y, 7):.7f}"
                )
            )
            if cell_id in seen_cell_ids:
                raise ValueError(f"duplicate population cell identifier: {cell_id}")
            seen_cell_ids.add(cell_id)
            raw_year = row.get("reference_year")
            try:
                year_value = float(raw_year)
                reference_year = int(year_value) if math.isfinite(year_value) else None
            except (TypeError, ValueError):
                reference_year = None
            cells.append(
                PopulationDemandCell(
                    cell_id=cell_id,
                    study_area_id=study_area_id,
                    population=population,
                    longitude=float(point.x),
                    latitude=float(point.y),
                    reference_year=reference_year,
                    geometry_wkt=source_geometry.intersection(boundary_geometry).wkt,
                )
            )
        excluded_population = out_of_area_population
        population_quality = {
            "source_record_count": len(population_frame),
            "processed_positive_demand_cell_count": len(cells),
            "observed_zero_cell_count": observed_zero_count,
            "invalid_population_cell_count": invalid_population_count,
            "invalid_geometry_cell_count": invalid_geometry_count,
            "out_of_area_population": out_of_area_population,
            "out_of_area_cell_count": out_of_area_cell_count,
            "nodata_cell_count": None,
            "cell_population_allocation": (
                "Feature population assigned by representative-point inclusion."
            ),
        }
    timing["population_preprocess_s"] = perf_counter() - population_started

    facilities = gpd.read_file(facilities_path).to_crs("EPSG:4326")
    if facility_types:
        facilities = facilities[facilities["facility_type"].isin(facility_types)].copy()

    boundary = gpd.read_file(boundary_path).to_crs("EPSG:4326")
    bounds = boundary.total_bounds
    longitude = (float(bounds[0]) + float(bounds[2])) / 2
    latitude = (float(bounds[1]) + float(bounds[3])) / 2
    zone = max(1, min(60, int((longitude + 180) // 6) + 1))
    epsg = (32600 if latitude >= 0 else 32700) + zone
    geographic_to_projected = Transformer.from_crs(
        "EPSG:4326",
        f"EPSG:{epsg}",
        always_xy=True,
    )

    projected_nodes: dict[str, tuple[float, float]] = {}
    for node_id, data in graph.nodes(data=True):
        longitude = float(data.get("x", 0))
        latitude = float(data.get("y", 0))
        projected_x, projected_y = geographic_to_projected.transform(
            longitude,
            latitude,
        )
        projected_nodes[str(node_id)] = (projected_x, projected_y)

    snapping_started = perf_counter()
    population_points = [
        (
            cell.cell_id,
            *geographic_to_projected.transform(cell.longitude, cell.latitude),
        )
        for cell in cells
    ]
    population_snap_records, population_nodes = snap_points(
        population_points,
        projected_nodes,
        maximum_population_snap_m,
        "population",
    )
    population_populations = {cell.cell_id: cell.population for cell in cells}
    population_node_distances = {
        record.source_id: record.snapping_distance_m or 0.0
        for record in population_snap_records
        if record.road_node is not None
    }

    facility_points = [
        (
            str(row["source_id"]),
            *geographic_to_projected.transform(
                float(row.geometry.centroid.x),
                float(row.geometry.centroid.y),
            ),
        )
        for _, row in facilities.iterrows()
    ]
    facility_snap_records, facility_nodes = snap_points(
        facility_points,
        projected_nodes,
        maximum_facility_snap_m,
        "facility",
    )
    facility_node_distances = {
        record.source_id: record.snapping_distance_m or 0.0
        for record in facility_snap_records
        if record.road_node is not None
    }
    timing["snapping_s"] = perf_counter() - snapping_started

    routing_started = perf_counter()
    results = compute_accessibility(
        graph,
        population_nodes,
        facility_nodes,
        population_populations,
        population_node_distances,
        facility_node_distances,
        connector_speed_mps,
    )
    unsnapped_cells = [record for record in population_snap_records if record.status != "snapped"]
    unsnapped_population = sum(
        population_populations.get(record.source_id, 0.0) for record in unsnapped_cells
    )
    for record in unsnapped_cells:
        results.append(
            AccessibilityResult(
                cell_id=record.source_id,
                population=population_populations.get(record.source_id, 0.0),
                road_node=None,
                snapping_distance_m=record.snapping_distance_m,
                nearest_facility_id=None,
                network_travel_time_s=None,
                connector_travel_time_s=None,
                total_travel_time_s=None,
                reachability_status=ReachabilityStatus.UNSNAPPED,
            )
        )
    total_valid_population = sum(population_populations.values())
    timing["routing_s"] = perf_counter() - routing_started

    timing["total_s"] = perf_counter() - started

    reachable_times = [
        float(result.total_travel_time_s)
        for result in results
        if result.total_travel_time_s is not None
        and result.reachability_status == ReachabilityStatus.REACHABLE
    ]
    return {
        "study_area_id": study_area_id,
        "algorithm_version": "healthreach-accessibility-v2",
        "travel_mode": "driving",
        "connector_model": "distance / 1.4 m/s",
        "maximum_population_snap_m": maximum_population_snap_m,
        "maximum_facility_snap_m": maximum_facility_snap_m,
        "demand_cell_count": len(cells),
        "total_valid_population": total_valid_population,
        "excluded_population": excluded_population,
        "unsnapped_population": unsnapped_population,
        "selected_mapped_facility_count": len(facility_nodes),
        "snapped_facility_count": len(facility_nodes),
        "coverage": [],
        "reachability_counts": {
            status.value: sum(1 for result in results if result.reachability_status == status)
            for status in ReachabilityStatus
        },
        "population_reachability": {
            status.value: sum(
                result.population for result in results if result.reachability_status == status
            )
            for status in ReachabilityStatus
        },
        "weighted_travel_time_seconds": {
            "sample_count": len(reachable_times),
        },
        "timing_seconds": timing,
        "limitations": (
            "OSM coverage may be incomplete.",
            "Population is modeled and snapped to the road graph.",
            "Travel speeds are parsed limits or documented road-category estimates.",
            "Connector costs are modeling assumptions.",
            "Network times do not establish actual service availability.",
        ),
        "_accessibility_results": results,
        "_population_cells": cells,
        "_population_snapping_records": population_snap_records,
        "_population_quality": population_quality,
    }
