"""Explicit, immutable snapshots of persisted accessibility baselines."""

import hashlib
import json
import os
import re
import shutil
import tempfile
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import cast

import geopandas as gpd
import numpy as np
import pandas as pd

from app.data_engineering.catalog import get_study_area, list_catalog
from app.data_engineering.storage import study_area_directory
from app.geospatial.network import validate_metric_crs
from app.geospatial.service import source_checksums
from app.optimization.schemas import BaselineContract

BASELINE_METADATA_FILE = "accessibility-analysis.json"
BASELINE_CELLS_FILE = "accessibility-cells.parquet"
BASELINE_CONTRACT_FILE = "baseline-contract.json"
BASELINE_REQUIRED_COLUMNS = {
    "cell_id",
    "study_area_id",
    "analysis_id",
    "population",
    "longitude",
    "latitude",
    "reachability_status",
    "snapping_status",
    "road_node",
    "snapping_distance_m",
    "total_travel_time_s",
    "geometry",
}
SAFE_ANALYSIS_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,119}$")
REQUIRED_SOURCE_CHECKSUMS = {"facilities.geojson", "roads.graphml"}


@dataclass(frozen=True)
class BaselineSnapshot:
    contract: BaselineContract
    directory: Path
    cells: gpd.GeoDataFrame


def _read_json_object(path: Path) -> dict[str, object]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise
    except (OSError, json.JSONDecodeError) as error:
        raise ValueError(f"Unable to read baseline metadata: {path.name}") from error
    if not isinstance(payload, dict):
        raise ValueError(f"Baseline metadata must be a JSON object: {path.name}")
    return cast(dict[str, object], payload)


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _validate_cells(
    cells: gpd.GeoDataFrame,
    study_area_id: str,
    analysis_id: str,
) -> None:
    missing = BASELINE_REQUIRED_COLUMNS - set(cells.columns)
    if missing:
        raise ValueError(
            "Baseline cell output is missing required fields: "
            + ", ".join(sorted(missing))
        )
    if cells.empty or cells.crs is None or not cells.crs.equals("EPSG:4326"):
        raise ValueError("Baseline cells must be nonempty and use EPSG:4326")
    cell_ids = cells["cell_id"]
    if (
        cell_ids.isna().any()
        or cell_ids.astype(str).str.strip().eq("").any()
        or cell_ids.astype(str).duplicated().any()
    ):
        raise ValueError("Baseline cell identifiers are missing or duplicated")
    if set(cells["study_area_id"].dropna().astype(str)) != {study_area_id}:
        raise ValueError("Baseline cells do not match the selected study area")
    if set(cells["analysis_id"].dropna().astype(str)) != {analysis_id}:
        raise ValueError("Baseline cells do not match the selected analysis")
    population = cells["population"].to_numpy(dtype=float)
    if not np.isfinite(population).all() or (population < 0).any():
        raise ValueError("Baseline cells contain missing or invalid population")
    longitudes = cells["longitude"].to_numpy(dtype=float)
    latitudes = cells["latitude"].to_numpy(dtype=float)
    if (
        not np.isfinite(longitudes).all()
        or not np.isfinite(latitudes).all()
        or (longitudes < -180).any()
        or (longitudes > 180).any()
        or (latitudes < -90).any()
        or (latitudes > 90).any()
    ):
        raise ValueError("Baseline cells contain invalid WGS84 demand coordinates")
    geometry = cells.geometry
    if (
        geometry.isna().any()
        or geometry.is_empty.any()
        or (~geometry.is_valid).any()
    ):
        raise ValueError("Baseline cells contain missing, empty, or invalid geometry")
    valid_states = {"reachable", "unreachable", "unsnapped"}
    if not set(cells["reachability_status"].dropna().astype(str)) <= valid_states:
        raise ValueError("Baseline cells contain unsupported reachability states")
    valid_snapping = {"snapped", "beyond_maximum", "invalid", "no_node"}
    if not set(cells["snapping_status"].dropna().astype(str)) <= valid_snapping:
        raise ValueError("Baseline cells contain unsupported snapping states")
    for row in cells.itertuples():
        reachability = str(row.reachability_status)
        snapping = str(row.snapping_status)
        travel_time = row.total_travel_time_s
        has_travel_time = not pd.isna(travel_time)
        if reachability == "reachable":
            if (
                snapping != "snapped"
                or not has_travel_time
                or not np.isfinite(float(travel_time))
                or float(travel_time) < 0
            ):
                raise ValueError("Reachable baseline cell has inconsistent route or snap state")
        elif reachability == "unreachable":
            if snapping != "snapped" or has_travel_time:
                raise ValueError("Unreachable baseline cell has inconsistent route or snap state")
        elif reachability == "unsnapped":
            if snapping == "snapped" or has_travel_time:
                raise ValueError("Unsnapped baseline cell has inconsistent route or snap state")
        else:
            raise ValueError("Baseline cells contain unsupported reachability states")
        if snapping == "snapped":
            distance = row.snapping_distance_m
            if (
                not isinstance(row.road_node, str)
                or not row.road_node.strip()
                or pd.isna(distance)
                or not np.isfinite(float(distance))
                or float(distance) < 0
            ):
                raise ValueError("Snapped baseline cell has invalid node or connector distance")


def _source_crs(study_area_id: str) -> str:
    road_records = [
        item
        for item in list_catalog(study_area_id)
        if item.dataset_id.endswith("-roads")
    ]
    if len(road_records) != 1 or not road_records[0].crs:
        raise ValueError("A single road catalog record with a declared CRS is required")
    return road_records[0].crs


def _contract_from_manifest(path: Path) -> BaselineContract:
    try:
        return BaselineContract.model_validate(_read_json_object(path))
    except (TypeError, ValueError) as error:
        raise ValueError("Baseline contract is invalid") from error


def _load_existing_snapshot(
    directory: Path,
    study_area_id: str,
    analysis_id: str,
    checksums: dict[str, str],
    source_road_crs: str,
    metric_crs: str,
) -> BaselineSnapshot:
    contract = _contract_from_manifest(directory / BASELINE_CONTRACT_FILE)
    if (
        contract.study_area_id != study_area_id
        or contract.baseline_analysis_id != analysis_id
        or contract.dataset_checksums != checksums
        or contract.source_road_crs != source_road_crs
        or contract.metric_crs != metric_crs
    ):
        raise ValueError("Existing baseline snapshot conflicts with current provenance")
    cells_path = directory / BASELINE_CELLS_FILE
    if _file_sha256(cells_path) != contract.baseline_cells_sha256:
        raise ValueError("Existing baseline snapshot cell checksum is invalid")
    try:
        cells = gpd.read_parquet(cells_path)
    except (OSError, ValueError) as error:
        raise ValueError("Existing baseline snapshot cells are unreadable") from error
    _validate_cells(cells, study_area_id, analysis_id)
    return BaselineSnapshot(contract, directory, cells)


def capture_baseline(
    study_area_id: str,
    baseline_analysis_id: str,
) -> BaselineSnapshot:
    """Capture or reload one named Phase 3 result without changing its source files."""

    if not SAFE_ANALYSIS_ID.fullmatch(baseline_analysis_id):
        raise ValueError("baseline_analysis_id has an invalid format")
    area = get_study_area(study_area_id)
    if area is None:
        raise ValueError("No configured study area matches this identifier")
    if area.projected_crs is None:
        raise ValueError("Study area has no configured metric CRS")
    metric_crs = validate_metric_crs(area.projected_crs).to_string()
    source_road_crs = _source_crs(study_area_id)

    source_directory = study_area_directory(study_area_id)
    current_checksums = source_checksums(source_directory)
    if not REQUIRED_SOURCE_CHECKSUMS <= set(current_checksums):
        raise ValueError("Baseline is missing required facility or road source checksums")
    if not (
        "population.tif" in current_checksums
        or "population.geojson" in current_checksums
    ):
        raise ValueError("Baseline is missing a population source checksum")
    root = source_directory / "optimization" / "baselines"
    destination = root / baseline_analysis_id
    if destination.exists():
        return _load_existing_snapshot(
            destination,
            study_area_id,
            baseline_analysis_id,
            current_checksums,
            source_road_crs,
            metric_crs,
        )

    metadata_path = source_directory / BASELINE_METADATA_FILE
    cells_path = source_directory / BASELINE_CELLS_FILE
    metadata = _read_json_object(metadata_path)
    if metadata.get("analysis_id") != baseline_analysis_id:
        raise ValueError("The requested baseline analysis ID is not the persisted analysis")
    if not cells_path.is_file():
        raise FileNotFoundError("Persisted baseline demand-cell output is unavailable")

    saved_checksums = metadata.get("dataset_checksums")
    if not isinstance(saved_checksums, dict) or saved_checksums != current_checksums:
        raise ValueError("Baseline source checksums do not match current source datasets")

    parameters_value = metadata.get("parameters")
    if not isinstance(parameters_value, dict):
        raise ValueError("Baseline analysis parameters are unavailable")
    parameters = cast(dict[str, object], parameters_value)
    facility_types_value = parameters.get("facility_types")
    if not isinstance(facility_types_value, list) or not all(
        isinstance(item, str) for item in facility_types_value
    ):
        raise ValueError("Baseline facility selection is unavailable")
    facility_count = metadata.get("selected_mapped_facility_count")
    if not isinstance(facility_count, int) or facility_count < 1:
        raise ValueError("Baseline has no selected mapped healthcare facilities")
    source_created_at = metadata.get("created_at")
    data_classification = metadata.get("data_classification")
    if not isinstance(source_created_at, str) or not isinstance(data_classification, str):
        raise ValueError("Baseline provenance metadata is incomplete")

    try:
        cells = gpd.read_parquet(cells_path)
    except (OSError, ValueError) as error:
        raise ValueError("Persisted baseline demand cells are unreadable") from error
    _validate_cells(cells, study_area_id, baseline_analysis_id)
    cells_sha256 = _file_sha256(cells_path)
    labels = ", ".join(sorted(facility_types_value)) or "all configured facility types"
    contract = BaselineContract(
        contract_version="1",
        study_area_id=study_area_id,
        baseline_analysis_id=baseline_analysis_id,
        baseline_label=f"Modeled mapped-facility baseline ({labels})",
        data_classification=data_classification,
        facility_types=tuple(sorted(facility_types_value)),
        selected_mapped_facility_count=facility_count,
        dataset_checksums=cast(dict[str, str], saved_checksums),
        analysis_parameters=parameters,
        source_road_crs=source_road_crs,
        metric_crs=metric_crs,
        baseline_cells_sha256=cells_sha256,
        source_created_at=source_created_at,
        captured_at=datetime.now(UTC).isoformat(),
    )
    root.mkdir(parents=True, exist_ok=True)
    temporary_directory = Path(tempfile.mkdtemp(prefix=".baseline-", dir=root))
    try:
        snapshot_cells_path = temporary_directory / BASELINE_CELLS_FILE
        shutil.copy2(cells_path, snapshot_cells_path)
        if _file_sha256(snapshot_cells_path) != cells_sha256:
            raise ValueError("Copied baseline cell output failed checksum validation")
        (temporary_directory / BASELINE_CONTRACT_FILE).write_text(
            json.dumps(contract.model_dump(mode="json"), indent=2, sort_keys=True),
            encoding="utf-8",
        )
        os.replace(temporary_directory, destination)
    finally:
        if temporary_directory.exists():
            shutil.rmtree(temporary_directory)
    return BaselineSnapshot(contract, destination, cells.copy())
