"""Separate, checksummed persistence for candidate and routing artifacts."""

import hashlib
import json
import math
import os
import re
import shutil
import tempfile
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import cast

import geopandas as gpd
import pandas as pd
from pydantic import ValidationError
from shapely.geometry import Point

from app.data_engineering.storage import study_area_directory
from app.geospatial.network import ROAD_SPEEDS_KMH
from app.optimization.baseline import BaselineSnapshot
from app.optimization.candidates import (
    CANDIDATE_ALGORITHM_VERSION,
    CANDIDATE_SET_SCHEMA_VERSION,
    CandidateGenerationResult,
    candidate_set_identity,
)
from app.optimization.routing import (
    ROUTING_ALGORITHM_VERSION,
    ROUTING_TIME_ABS_TOLERANCE_S,
    ROUTING_TIME_REL_TOLERANCE,
    CandidateRoutingResult,
)
from app.optimization.schemas import (
    BaselineContract,
    CandidateGenerationParameters,
    CandidateRecord,
    CandidateRoutingCompletion,
    CandidateRoutingDemand,
    CandidateRoutingRecord,
    CandidateSupportRecord,
)

ARTIFACT_ID_PATTERN = re.compile(r"^[0-9a-f]{24}$")
CANDIDATE_FILE_NAMES = {
    "candidates": "candidates.parquet",
    "support": "support.parquet",
    "routing_demands": "routing-demands.parquet",
}
ROUTING_FILE_NAMES = {
    "relations": "relations.parquet",
    "candidate_status": "candidate-status.parquet",
}


def optimization_directory(study_area_id: str) -> Path:
    directory = study_area_directory(study_area_id) / "optimization"
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _read_manifest(path: Path) -> dict[str, object]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise
    except (OSError, json.JSONDecodeError) as error:
        raise ValueError(f"Unable to read optimization manifest: {path.name}") from error
    if not isinstance(value, dict):
        raise ValueError(f"Optimization manifest must be an object: {path.name}")
    return cast(dict[str, object], value)


def _validate_artifact_files(
    directory: Path,
    manifest: dict[str, object],
    filenames: dict[str, str],
) -> None:
    expected = manifest.get("file_checksums")
    if not isinstance(expected, dict):
        raise ValueError("Artifact manifest is missing file checksums")
    expected_names = set(filenames.values())
    if set(expected) != expected_names:
        raise ValueError("Artifact manifest checksums do not cover the expected data files")
    actual_names = {
        path.name
        for path in directory.iterdir()
        if path.is_file() and path.name != "manifest.json"
    }
    if actual_names != expected_names:
        raise ValueError("Optimization artifact contains missing or unchecksummed files")
    for name in filenames.values():
        path = directory / name
        if not path.is_file() or expected.get(name) != _sha256(path):
            raise ValueError(f"Optimization artifact file is missing or changed: {name}")


def _write_manifest(directory: Path, payload: dict[str, object], filenames: dict[str, str]) -> None:
    payload["file_checksums"] = {
        name: _sha256(directory / name) for name in filenames.values()
    }
    (directory / "manifest.json").write_text(
        json.dumps(payload, indent=2, sort_keys=True, allow_nan=False),
        encoding="utf-8",
    )


def _atomic_artifact_directory(
    destination: Path,
    write_artifact: Callable[[Path], None],
) -> None:
    if destination.exists():
        raise FileExistsError(f"Optimization artifact already exists: {destination.name}")
    temporary_directory = Path(
        tempfile.mkdtemp(prefix=f".{destination.name}-", dir=destination.parent)
    )
    try:
        write_artifact(temporary_directory)
        os.replace(temporary_directory, destination)
    finally:
        if temporary_directory.exists():
            shutil.rmtree(temporary_directory)


def _candidate_frame(result: CandidateGenerationResult) -> gpd.GeoDataFrame:
    return gpd.GeoDataFrame(
        [candidate.model_dump(mode="json") for candidate in result.candidates],
        geometry=list(result.candidate_geometries),
        crs="EPSG:4326",
    )


def _candidate_support_frame(result: CandidateGenerationResult) -> pd.DataFrame:
    return pd.DataFrame(
        [record.model_dump(mode="json") for record in result.support],
        columns=["candidate_id", "demand_cell_id", "population"],
    )


def _routing_demand_frame(result: CandidateGenerationResult) -> pd.DataFrame:
    return pd.DataFrame(
        [record.model_dump(mode="json") for record in result.routing_demands],
        columns=[
            "demand_cell_id",
            "population",
            "graph_node_id",
            "snapping_distance_m",
        ],
    )


def _candidate_manifest(
    baseline: BaselineSnapshot,
    result: CandidateGenerationResult,
) -> dict[str, object]:
    return {
        "artifact_type": "candidate_set",
        "artifact_version": CANDIDATE_SET_SCHEMA_VERSION,
        "candidate_set_schema_version": CANDIDATE_SET_SCHEMA_VERSION,
        "candidate_set_id": result.candidate_set_id,
        "study_area_id": baseline.contract.study_area_id,
        "baseline_analysis_id": baseline.contract.baseline_analysis_id,
        "baseline_contract": baseline.contract.model_dump(mode="json"),
        "baseline_cells_sha256": baseline.contract.baseline_cells_sha256,
        "dataset_checksums": baseline.contract.dataset_checksums,
        "source_road_crs": baseline.contract.source_road_crs,
        "normalized_graph_crs": "EPSG:4326",
        "metric_crs": baseline.contract.metric_crs,
        "candidate_generation_parameters": result.parameters.model_dump(mode="json"),
        "candidate_algorithm_version": result.summary["candidate_algorithm_version"],
        "summary": result.summary,
        "candidate_count": len(result.candidates),
        "support_record_count": len(result.support),
        "routing_demand_count": len(result.routing_demands),
        "created_at": datetime.now(UTC).isoformat(),
    }


def _validate_candidate_result(
    result: CandidateGenerationResult,
) -> None:
    if not result.candidates or not result.routing_demands:
        raise ValueError("Candidate artifact must include candidates and eligible demand")
    candidate_ids = {candidate.candidate_id for candidate in result.candidates}
    demand_ids = {demand.demand_cell_id for demand in result.routing_demands}
    if len(candidate_ids) != len(result.candidates):
        raise ValueError("Candidate artifact contains duplicate candidate IDs")
    if len(demand_ids) != len(result.routing_demands):
        raise ValueError("Candidate artifact contains duplicate demand-cell IDs")
    if any(record.candidate_id not in candidate_ids for record in result.support):
        raise ValueError("Candidate support references an unknown candidate")
    supported_ids = [record.demand_cell_id for record in result.support]
    if len(set(supported_ids)) != len(supported_ids) or set(supported_ids) != demand_ids:
        raise ValueError("Candidate support does not partition the eligible demand cells")
    demand_populations = {
        demand.demand_cell_id: demand.population for demand in result.routing_demands
    }
    if any(
        not math.isclose(
            record.population,
            demand_populations.get(record.demand_cell_id, math.nan),
            rel_tol=1e-12,
            abs_tol=1e-9,
        )
        for record in result.support
    ):
        raise ValueError("Candidate support population conflicts with routing demand")
    support_by_candidate: dict[str, list[CandidateSupportRecord]] = {}
    for record in result.support:
        support_by_candidate.setdefault(record.candidate_id, []).append(record)
    for candidate in result.candidates:
        if (
            candidate.candidate_set_id != result.candidate_set_id
            or candidate.candidate_algorithm_version != CANDIDATE_ALGORITHM_VERSION
            or candidate.threshold_minutes != result.parameters.threshold_minutes
            or candidate.requested_candidate_count
            != result.parameters.target_candidate_count
            or candidate.minimum_spacing_m != result.parameters.minimum_spacing_m
            or candidate.maximum_snap_distance_m
            != result.parameters.maximum_snap_distance_m
            or candidate.max_iterations != result.parameters.max_iterations
        ):
            raise ValueError("Candidate row parameters do not match its candidate set")
        records = support_by_candidate.get(candidate.candidate_id, [])
        if (
            len(records) != candidate.supporting_demand_cell_count
            or candidate.anchor_cell_id
            not in {record.demand_cell_id for record in records}
            or abs(sum(item.population for item in records) - candidate.support_population)
            > max(1e-8, candidate.support_population * 1e-10)
        ):
            raise ValueError("Candidate support counts do not reconcile")
        expected_candidate_id = hashlib.sha256(
            f"{result.candidate_set_id}:{candidate.anchor_cell_id}".encode()
        ).hexdigest()[:24]
        if candidate.candidate_id != expected_candidate_id:
            raise ValueError("Candidate ID does not match its stable anchor identity")
    if len(result.candidate_geometries) != len(result.candidates):
        raise ValueError("Candidate geometries do not match candidate records")
    for candidate_record, geometry in zip(
        result.candidates,
        result.candidate_geometries,
        strict=True,
    ):
        if (
            not isinstance(geometry, Point)
            or geometry.is_empty
            or not geometry.is_valid
            or geometry.x != candidate_record.longitude
            or geometry.y != candidate_record.latitude
        ):
            raise ValueError("Candidate point geometry conflicts with its coordinates")


def store_candidate_set(
    baseline: BaselineSnapshot,
    result: CandidateGenerationResult,
) -> Path:
    """Persist a candidate pool without modifying Phase 3 or Phase 4 artifacts."""

    _validate_candidate_result(result)
    if (
        result.candidate_set_id
        != result.candidate_set_id.lower()
        or not ARTIFACT_ID_PATTERN.fullmatch(result.candidate_set_id)
    ):
        raise ValueError("candidate_set_id has an invalid format")
    if result.candidate_set_id != candidate_set_identity(
        baseline.contract.study_area_id,
        baseline.contract.baseline_analysis_id,
        baseline.contract.baseline_cells_sha256,
        baseline.contract.dataset_checksums,
        result.parameters,
    ):
        raise ValueError("Candidate set ID does not match its provenance and parameters")
    if any(
        candidate.source_baseline_analysis_id != baseline.contract.baseline_analysis_id
        for candidate in result.candidates
    ):
        raise ValueError("Candidate records do not match the selected baseline")
    parent = optimization_directory(baseline.contract.study_area_id) / "candidate-sets"
    parent.mkdir(parents=True, exist_ok=True)
    destination = parent / result.candidate_set_id
    if destination.exists():
        loaded = load_candidate_set(
            baseline.contract.study_area_id,
            result.candidate_set_id,
            baseline.contract,
        )
        if (
            loaded.candidates != result.candidates
            or loaded.support != result.support
            or loaded.routing_demands != result.routing_demands
            or loaded.parameters != result.parameters
            or loaded.summary != result.summary
        ):
            raise ValueError("Existing candidate artifact conflicts with deterministic output")
        return destination

    def write(directory: Path) -> None:
        _candidate_frame(result).to_parquet(directory / CANDIDATE_FILE_NAMES["candidates"])
        _candidate_support_frame(result).to_parquet(
            directory / CANDIDATE_FILE_NAMES["support"],
            index=False,
        )
        _routing_demand_frame(result).to_parquet(
            directory / CANDIDATE_FILE_NAMES["routing_demands"],
            index=False,
        )
        _write_manifest(
            directory,
            _candidate_manifest(baseline, result),
            CANDIDATE_FILE_NAMES,
        )

    _atomic_artifact_directory(destination, write)
    return destination


def load_candidate_set(
    study_area_id: str,
    candidate_set_id: str,
    expected_baseline: BaselineContract | None = None,
) -> CandidateGenerationResult:
    """Reload and validate a persisted candidate set and its support relation."""

    if not ARTIFACT_ID_PATTERN.fullmatch(candidate_set_id):
        raise ValueError("candidate_set_id has an invalid format")
    directory = (
        optimization_directory(study_area_id)
        / "candidate-sets"
        / candidate_set_id
    )
    manifest = _read_manifest(directory / "manifest.json")
    if (
        manifest.get("artifact_type") != "candidate_set"
        or manifest.get("artifact_version") != CANDIDATE_SET_SCHEMA_VERSION
        or manifest.get("candidate_set_schema_version") != CANDIDATE_SET_SCHEMA_VERSION
        or manifest.get("candidate_set_id") != candidate_set_id
        or manifest.get("study_area_id") != study_area_id
    ):
        raise ValueError("Candidate artifact manifest identity is inconsistent")
    baseline_contract_value = manifest.get("baseline_contract")
    if not isinstance(baseline_contract_value, dict):
        raise ValueError("Candidate artifact is missing its baseline contract")
    baseline_contract = BaselineContract.model_validate(baseline_contract_value)
    if (
        baseline_contract.study_area_id != study_area_id
        or baseline_contract.baseline_analysis_id != manifest.get("baseline_analysis_id")
        or baseline_contract.dataset_checksums != manifest.get("dataset_checksums")
        or baseline_contract.baseline_cells_sha256
        != manifest.get("baseline_cells_sha256")
    ):
        raise ValueError("Candidate artifact baseline contract does not reconcile")
    if expected_baseline is not None and (
        manifest.get("baseline_analysis_id") != expected_baseline.baseline_analysis_id
        or manifest.get("dataset_checksums") != expected_baseline.dataset_checksums
        or manifest.get("baseline_cells_sha256") != expected_baseline.baseline_cells_sha256
        or manifest.get("baseline_contract")
        != expected_baseline.model_dump(mode="json")
    ):
        raise ValueError("Candidate artifact does not match the selected baseline")
    _validate_artifact_files(directory, manifest, CANDIDATE_FILE_NAMES)
    parameters_value = manifest.get("candidate_generation_parameters")
    baseline_analysis_id = manifest.get("baseline_analysis_id")
    baseline_cells_sha256 = manifest.get("baseline_cells_sha256")
    checksums_value = manifest.get("dataset_checksums")
    if (
        not isinstance(parameters_value, dict)
        or not isinstance(baseline_analysis_id, str)
        or not isinstance(baseline_cells_sha256, str)
        or not isinstance(checksums_value, dict)
        or not all(
            isinstance(key, str) and isinstance(value, str)
            for key, value in checksums_value.items()
        )
    ):
        raise ValueError("Candidate artifact provenance fields are invalid")
    parameters = CandidateGenerationParameters.model_validate(parameters_value)
    if candidate_set_identity(
        study_area_id,
        baseline_analysis_id,
        baseline_cells_sha256,
        cast(dict[str, str], checksums_value),
        parameters,
    ) != candidate_set_id:
        raise ValueError("Candidate artifact deterministic identity does not reconcile")
    try:
        candidate_frame = gpd.read_parquet(directory / CANDIDATE_FILE_NAMES["candidates"])
        support_frame = pd.read_parquet(directory / CANDIDATE_FILE_NAMES["support"])
        demand_frame = pd.read_parquet(directory / CANDIDATE_FILE_NAMES["routing_demands"])
    except (OSError, ValueError) as error:
        raise ValueError("Candidate artifact files are unreadable") from error
    if candidate_frame.crs is None or not candidate_frame.crs.equals("EPSG:4326"):
        raise ValueError("Candidate geometries must use EPSG:4326")
    candidate_records: list[CandidateRecord] = []
    geometries: list[Point] = []
    for row in candidate_frame.itertuples():
        values = row._asdict()
        values.pop("Index", None)
        geometry = values.pop("geometry")
        candidate_records.append(CandidateRecord.model_validate(values))
        geometries.append(geometry)
    support_records = [
        CandidateSupportRecord.model_validate(row)
        for row in support_frame.to_dict(orient="records")
    ]
    demand_records = [
        CandidateRoutingDemand.model_validate(row)
        for row in demand_frame.to_dict(orient="records")
    ]
    summary_value = manifest.get("summary")
    if not isinstance(summary_value, dict):
        raise ValueError("Candidate artifact manifest is missing its summary")
    result = CandidateGenerationResult(
        candidate_set_id=candidate_set_id,
        candidates=tuple(candidate_records),
        support=tuple(support_records),
        routing_demands=tuple(demand_records),
        candidate_geometries=tuple(geometries),
        summary=cast(dict[str, object], summary_value),
        parameters=parameters,
    )
    _validate_candidate_result(result)
    if any(
        candidate.source_baseline_analysis_id != baseline_contract.baseline_analysis_id
        or candidate.metric_crs != baseline_contract.metric_crs
        for candidate in result.candidates
    ):
        raise ValueError("Candidate rows do not match their baseline contract")
    if (
        manifest.get("candidate_count") != len(result.candidates)
        or manifest.get("support_record_count") != len(result.support)
        or manifest.get("routing_demand_count") != len(result.routing_demands)
    ):
        raise ValueError("Candidate artifact manifest counts do not reconcile")
    return result


def _routing_identity(
    candidate_set: CandidateGenerationResult,
    result: CandidateRoutingResult,
) -> str:
    value = {
        "algorithm_version": result.algorithm_version,
        "candidate_set_id": candidate_set.candidate_set_id,
        "connector_speed_mps": result.connector_speed_mps,
        "demand_cell_ids": list(result.demand_cell_ids),
        "routed_candidate_ids": list(result.routed_candidate_ids),
    }
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()[:24]


def _canonical_sha256(value: object) -> str:
    encoded = json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _routing_input_checksums(
    candidate_set: CandidateGenerationResult,
) -> tuple[str, str]:
    candidates_by_id = sorted(
        zip(candidate_set.candidates, candidate_set.candidate_geometries, strict=True),
        key=lambda item: item[0].candidate_id,
    )
    candidates = {
        "candidate_set_id": candidate_set.candidate_set_id,
        "candidates": [
            item.model_dump(mode="json")
            for item, _ in candidates_by_id
        ],
        "support": [
            item.model_dump(mode="json")
            for item in sorted(
                candidate_set.support,
                key=lambda row: (row.candidate_id, row.demand_cell_id),
            )
        ],
        "geometries_wkb": [
            geometry.wkb_hex for _, geometry in candidates_by_id
        ],
    }
    demands = [
        item.model_dump(mode="json")
        for item in sorted(
            candidate_set.routing_demands,
            key=lambda row: row.demand_cell_id,
        )
    ]
    return _canonical_sha256(candidates), _canonical_sha256(demands)


def _baseline_connector_speed(baseline: BaselineContract) -> float:
    value = baseline.analysis_parameters.get("connector_speed_mps")
    if (
        not isinstance(value, (int, float))
        or not math.isfinite(float(value))
        or float(value) <= 0
    ):
        raise ValueError("Baseline connector-speed assumption is invalid or unavailable")
    return float(value)


def _routing_manifest(
    baseline: BaselineContract,
    candidate_set: CandidateGenerationResult,
    result: CandidateRoutingResult,
    routing_id: str,
) -> dict[str, object]:
    complete = sum(item.status.value == "complete" for item in result.completions)
    incomplete = sum(item.status.value == "uncomputed" for item in result.completions)
    ineligible = sum(item.status.value == "ineligible" for item in result.completions)
    candidate_artifact_sha256, demand_artifact_sha256 = _routing_input_checksums(
        candidate_set
    )
    graph_source_sha256 = baseline.dataset_checksums.get("roads.graphml")
    return {
        "artifact_type": "candidate_routing_relation",
        "artifact_version": 2,
        "routing_id": routing_id,
        "study_area_id": baseline.study_area_id,
        "baseline_analysis_id": baseline.baseline_analysis_id,
        "baseline_contract": baseline.model_dump(mode="json"),
        "dataset_checksums": baseline.dataset_checksums,
        "baseline_cells_sha256": baseline.baseline_cells_sha256,
        "candidate_set_id": candidate_set.candidate_set_id,
        "candidate_artifact_sha256": candidate_artifact_sha256,
        "demand_artifact_sha256": demand_artifact_sha256,
        "graph_source_sha256": graph_source_sha256,
        "source_road_crs": baseline.source_road_crs,
        "normalized_graph_crs": "EPSG:4326",
        "metric_crs": baseline.metric_crs,
        "routing_algorithm_version": result.algorithm_version,
        "software_model_version": result.algorithm_version,
        "directionality": (
            "Demand-to-candidate travel semantics; Dijkstra starts at candidate "
            "nodes in the reversed directed road graph."
        ),
        "parallel_edge_handling": (
            "NetworkX weighted MultiDiGraph routing selects the minimum travel-time "
            "edge for each parallel transition."
        ),
        "edge_weight": "travel_time_s",
        "road_speed_profile_kmh": dict(ROAD_SPEEDS_KMH),
        "unknown_road_type_speed_kmh": 35.0,
        "edge_speed_selection": (
            "Use a valid recorded speed; otherwise use the road-category profile, "
            "with 35 km/h for unknown categories."
        ),
        "edge_time_formula": "3.6 * length_m / speed_kmh",
        "connector_speed_mps": result.connector_speed_mps,
        "routing_configuration": {
            "algorithm_version": result.algorithm_version,
            "connector_speed_mps": result.connector_speed_mps,
            "threshold_minutes": candidate_set.parameters.threshold_minutes,
            "graph_source_sha256": graph_source_sha256,
        },
        "connector_time_handling": (
            "Candidate and demand snap distances are each divided by the recorded "
            "connector speed and added to network travel time."
        ),
        "sparse_relation": True,
        "reachable_relation_count": len(result.relations),
        "demand_cell_count": len(result.demand_cell_ids),
        "eligible_demand_count": len(candidate_set.routing_demands),
        "candidate_count": len(candidate_set.candidates),
        "candidate_ids": sorted(item.candidate_id for item in candidate_set.candidates),
        "completion_record_count": len(result.completions),
        "complete_candidate_count": complete,
        "uncomputed_candidate_count": incomplete,
        "ineligible_candidate_count": ineligible,
        "routed_candidate_ids": list(result.routed_candidate_ids),
        "demand_cell_ids": list(result.demand_cell_ids),
        "created_at": datetime.now(UTC).isoformat(),
    }


def _routing_relation_frame(result: CandidateRoutingResult) -> pd.DataFrame:
    columns = list(CandidateRoutingRecord.model_fields)
    return pd.DataFrame(
        [record.model_dump(mode="json") for record in result.relations],
        columns=columns,
    )


def _routing_completion_frame(result: CandidateRoutingResult) -> pd.DataFrame:
    columns = list(CandidateRoutingCompletion.model_fields)
    return pd.DataFrame(
        [record.model_dump(mode="json") for record in result.completions],
        columns=columns,
    )


def _validate_routing_result(
    baseline: BaselineContract,
    candidate_set: CandidateGenerationResult,
    result: CandidateRoutingResult,
) -> None:
    if result.algorithm_version != ROUTING_ALGORITHM_VERSION:
        raise ValueError("Routing algorithm version is unsupported")
    configured_speed = _baseline_connector_speed(baseline)
    if result.connector_speed_mps != configured_speed:
        raise ValueError("Routing connector speed conflicts with the baseline")
    if not baseline.dataset_checksums.get("roads.graphml"):
        raise ValueError("Baseline road graph checksum is unavailable")
    demand_ids = set(result.demand_cell_ids)
    demand_by_id = {
        demand.demand_cell_id: demand for demand in candidate_set.routing_demands
    }
    if len(demand_ids) != len(result.demand_cell_ids) or demand_ids != set(demand_by_id):
        raise ValueError("Routing demand universe conflicts with the candidate set")
    candidate_by_id = {
        candidate.candidate_id: candidate for candidate in candidate_set.candidates
    }
    if len(candidate_by_id) != len(candidate_set.candidates):
        raise ValueError("Candidate set contains duplicate candidate identifiers")
    completion_by_id = {
        completion.candidate_id: completion for completion in result.completions
    }
    if (
        len(completion_by_id) != len(result.completions)
        or set(completion_by_id) != set(candidate_by_id)
    ):
        raise ValueError("Routing completion records do not match the candidate set")
    complete_ids = {
        item.candidate_id
        for item in result.completions
        if item.status.value == "complete"
    }
    if set(result.routed_candidate_ids) != complete_ids:
        raise ValueError("Routed candidate IDs do not match completed routing records")
    relation_keys: set[tuple[str, str]] = set()
    relation_counts: dict[str, int] = {}
    for relation in result.relations:
        key = (relation.candidate_id, relation.demand_cell_id)
        if key in relation_keys:
            raise ValueError("Routing relation contains duplicate candidate-demand pairs")
        relation_keys.add(key)
        relation_counts[relation.candidate_id] = (
            relation_counts.get(relation.candidate_id, 0) + 1
        )
        if (
            relation.candidate_id not in candidate_by_id
            or relation.demand_cell_id not in demand_ids
            or relation.reachability_status.value != "reachable"
        ):
            raise ValueError("Routing relation contains an invalid reachable pair")
        candidate = candidate_by_id[relation.candidate_id]
        demand = demand_by_id[relation.demand_cell_id]
        if candidate.eligibility_status.value != "eligible":
            raise ValueError("Routing relation references an ineligible candidate")
        if (
            relation.candidate_id not in completion_by_id
            or completion_by_id[relation.candidate_id].status.value != "complete"
        ):
            raise ValueError("Routing relation references a candidate without completed routing")
        if candidate.snap_distance_m is None:
            raise ValueError("Routing candidate has no snap distance")
        expected_candidate_connector = candidate.snap_distance_m / configured_speed
        expected_demand_connector = demand.snapping_distance_m / configured_speed
        if not math.isclose(
            relation.candidate_connector_travel_time_s,
            expected_candidate_connector,
            rel_tol=ROUTING_TIME_REL_TOLERANCE,
            abs_tol=ROUTING_TIME_ABS_TOLERANCE_S,
        ):
            raise ValueError("Candidate connector time conflicts with candidate snap distance")
        if not math.isclose(
            relation.demand_connector_travel_time_s,
            expected_demand_connector,
            rel_tol=ROUTING_TIME_REL_TOLERANCE,
            abs_tol=ROUTING_TIME_ABS_TOLERANCE_S,
        ):
            raise ValueError("Demand connector time conflicts with demand snap distance")
        if not math.isclose(
            relation.total_travel_time_s,
            relation.network_travel_time_s
            + relation.candidate_connector_travel_time_s
            + relation.demand_connector_travel_time_s,
            rel_tol=ROUTING_TIME_REL_TOLERANCE,
            abs_tol=ROUTING_TIME_ABS_TOLERANCE_S,
        ):
            raise ValueError("Routing total time does not reconcile with its components")
    for candidate_id, completion in completion_by_id.items():
        candidate = candidate_by_id[candidate_id]
        if completion.demand_cell_count != len(demand_ids):
            raise ValueError("Routing completion demand count does not reconcile")
        if candidate.eligibility_status.value == "ineligible":
            if completion.status.value != "ineligible":
                raise ValueError("Ineligible candidate has a routing completion status")
            continue
        if completion.status.value == "ineligible":
            raise ValueError("Eligible candidate is marked ineligible for routing")
        if completion.status.value == "complete":
            if relation_counts.get(candidate_id, 0) != completion.reachable_pair_count:
                raise ValueError("Routing completion count does not match sparse relation")
            if (
                completion.unreachable_pair_count
                != completion.demand_cell_count - completion.reachable_pair_count
            ):
                raise ValueError("Routing completion unreachable count does not reconcile")
        elif completion.status.value == "uncomputed":
            if relation_counts.get(candidate_id, 0):
                raise ValueError("Uncomputed candidate has persisted routing pairs")


def store_routing_result(
    baseline: BaselineContract,
    candidate_set: CandidateGenerationResult,
    result: CandidateRoutingResult,
) -> Path:
    """Persist reachable pairs plus explicit per-candidate completion state."""

    if candidate_set.candidate_set_id != candidate_set_identity(
        baseline.study_area_id,
        baseline.baseline_analysis_id,
        baseline.baseline_cells_sha256,
        baseline.dataset_checksums,
        candidate_set.parameters,
    ):
        raise ValueError("Routing candidate set does not match the selected baseline")
    if any(
        candidate.source_baseline_analysis_id != baseline.baseline_analysis_id
        for candidate in candidate_set.candidates
    ):
        raise ValueError("Routing candidate records do not match the selected baseline")
    _validate_routing_result(baseline, candidate_set, result)

    routing_id = _routing_identity(candidate_set, result)
    parent = optimization_directory(baseline.study_area_id) / "routing-relations"
    parent.mkdir(parents=True, exist_ok=True)
    destination = parent / routing_id
    if destination.exists():
        loaded = load_routing_result(
            baseline.study_area_id,
            routing_id,
            candidate_set,
            baseline,
        )
        if loaded != result:
            raise ValueError("Existing routing artifact conflicts with deterministic output")
        return destination

    def write(directory: Path) -> None:
        _routing_relation_frame(result).to_parquet(
            directory / ROUTING_FILE_NAMES["relations"],
            index=False,
        )
        _routing_completion_frame(result).to_parquet(
            directory / ROUTING_FILE_NAMES["candidate_status"],
            index=False,
        )
        _write_manifest(
            directory,
            _routing_manifest(baseline, candidate_set, result, routing_id),
            ROUTING_FILE_NAMES,
        )

    _atomic_artifact_directory(destination, write)
    return destination


def load_routing_result(
    study_area_id: str,
    routing_id: str,
    candidate_set: CandidateGenerationResult,
    expected_baseline: BaselineContract | None = None,
) -> CandidateRoutingResult:
    """Reload routing only when its externally selected baseline is supplied.

    Raises:
        ValueError: If the expected baseline is omitted or artifact provenance
            does not match it.
    """

    if expected_baseline is None:
        raise ValueError("expected_baseline is required to load routing results")
    if not ARTIFACT_ID_PATTERN.fullmatch(routing_id):
        raise ValueError("routing_id has an invalid format")
    expected_candidate_set_id = candidate_set_identity(
        expected_baseline.study_area_id,
        expected_baseline.baseline_analysis_id,
        expected_baseline.baseline_cells_sha256,
        expected_baseline.dataset_checksums,
        candidate_set.parameters,
    )
    if candidate_set.candidate_set_id != expected_candidate_set_id:
        raise ValueError("Candidate set identity does not match the selected baseline")
    if any(
        candidate.candidate_set_id != candidate_set.candidate_set_id
        or candidate.source_baseline_analysis_id
        != expected_baseline.baseline_analysis_id
        for candidate in candidate_set.candidates
    ):
        raise ValueError("Candidate records do not match the selected baseline")
    directory = optimization_directory(study_area_id) / "routing-relations" / routing_id
    manifest = _read_manifest(directory / "manifest.json")
    if (
        manifest.get("artifact_type") != "candidate_routing_relation"
        or manifest.get("artifact_version") != 2
        or manifest.get("routing_id") != routing_id
        or manifest.get("study_area_id") != study_area_id
        or manifest.get("candidate_set_id") != candidate_set.candidate_set_id
    ):
        raise ValueError("Routing artifact manifest identity is inconsistent")
    baseline_contract_value = manifest.get("baseline_contract")
    if not isinstance(baseline_contract_value, dict):
        raise ValueError("Routing artifact is missing its baseline contract")
    baseline_contract = BaselineContract.model_validate(baseline_contract_value)
    if (
        baseline_contract.study_area_id != study_area_id
        or baseline_contract.baseline_analysis_id != manifest.get("baseline_analysis_id")
        or baseline_contract.dataset_checksums != manifest.get("dataset_checksums")
        or baseline_contract.baseline_cells_sha256
        != manifest.get("baseline_cells_sha256")
        or manifest.get("graph_source_sha256")
        != baseline_contract.dataset_checksums.get("roads.graphml")
    ):
        raise ValueError("Routing artifact baseline contract does not reconcile")
    if (
        expected_baseline.study_area_id != study_area_id
        or manifest.get("baseline_analysis_id")
        != expected_baseline.baseline_analysis_id
        or manifest.get("dataset_checksums") != expected_baseline.dataset_checksums
        or manifest.get("baseline_cells_sha256") != expected_baseline.baseline_cells_sha256
        or manifest.get("baseline_contract")
        != expected_baseline.model_dump(mode="json")
    ):
        raise ValueError("Routing artifact does not match the selected baseline")
    if (
        manifest.get("baseline_contract")
        != baseline_contract.model_dump(mode="json")
        or manifest.get("source_road_crs") != baseline_contract.source_road_crs
        or manifest.get("metric_crs") != baseline_contract.metric_crs
    ):
        raise ValueError("Routing artifact baseline metadata is inconsistent")
    _validate_artifact_files(directory, manifest, ROUTING_FILE_NAMES)
    try:
        relations_frame = pd.read_parquet(directory / ROUTING_FILE_NAMES["relations"])
        completion_frame = pd.read_parquet(directory / ROUTING_FILE_NAMES["candidate_status"])
    except (OSError, ValueError) as error:
        raise ValueError("Routing artifact files are unreadable") from error
    try:
        relations = tuple(
            CandidateRoutingRecord.model_validate(row)
            for row in relations_frame.to_dict(orient="records")
        )
        completions = tuple(
            CandidateRoutingCompletion.model_validate(row)
            for row in completion_frame.to_dict(orient="records")
        )
    except ValidationError as error:
        raise ValueError("Routing artifact contains an invalid routing schema") from error
    demand_ids_value = manifest.get("demand_cell_ids")
    if not isinstance(demand_ids_value, list) or not all(
        isinstance(item, str) for item in demand_ids_value
    ):
        raise ValueError("Routing artifact demand identifiers are invalid")
    demand_ids = tuple(sorted(demand_ids_value))
    routed_ids_value = manifest.get("routed_candidate_ids")
    if not isinstance(routed_ids_value, list) or not all(
        isinstance(item, str) for item in routed_ids_value
    ):
        raise ValueError("Routing artifact routed-candidate identifiers are invalid")
    connector_speed_value = manifest.get("connector_speed_mps")
    if (
        not isinstance(connector_speed_value, (int, float))
        or not math.isfinite(float(connector_speed_value))
        or float(connector_speed_value) <= 0
    ):
        raise ValueError("Routing artifact connector speed is invalid")
    candidate_artifact_sha256, demand_artifact_sha256 = _routing_input_checksums(
        candidate_set
    )
    graph_source_sha256 = baseline_contract.dataset_checksums.get("roads.graphml")
    expected_configuration = {
        "algorithm_version": ROUTING_ALGORITHM_VERSION,
        "connector_speed_mps": float(connector_speed_value),
        "threshold_minutes": candidate_set.parameters.threshold_minutes,
        "graph_source_sha256": graph_source_sha256,
    }
    if (
        manifest.get("routing_algorithm_version") != ROUTING_ALGORITHM_VERSION
        or manifest.get("software_model_version") != ROUTING_ALGORITHM_VERSION
        or manifest.get("candidate_artifact_sha256") != candidate_artifact_sha256
        or manifest.get("demand_artifact_sha256") != demand_artifact_sha256
        or manifest.get("graph_source_sha256") != graph_source_sha256
        or manifest.get("routing_configuration") != expected_configuration
    ):
        raise ValueError("Routing artifact configuration or input identity is inconsistent")
    configured_speed = _baseline_connector_speed(baseline_contract)
    if float(connector_speed_value) != configured_speed:
        raise ValueError("Routing connector speed conflicts with the baseline")
    result = CandidateRoutingResult(
        relations=relations,
        completions=completions,
        routed_candidate_ids=tuple(sorted(routed_ids_value)),
        demand_cell_ids=demand_ids,
        connector_speed_mps=float(connector_speed_value),
        algorithm_version=ROUTING_ALGORITHM_VERSION,
    )
    _validate_routing_result(baseline_contract, candidate_set, result)
    completion_counts = {
        status: sum(item.status.value == status for item in result.completions)
        for status in ("complete", "uncomputed", "ineligible")
    }
    expected_counts = {
        "candidate_count": len(candidate_set.candidates),
        "candidate_ids": sorted(item.candidate_id for item in candidate_set.candidates),
        "eligible_demand_count": len(candidate_set.routing_demands),
        "demand_cell_count": len(result.demand_cell_ids),
        "demand_cell_ids": list(result.demand_cell_ids),
        "reachable_relation_count": len(result.relations),
        "completion_record_count": len(result.completions),
        "complete_candidate_count": completion_counts["complete"],
        "uncomputed_candidate_count": completion_counts["uncomputed"],
        "ineligible_candidate_count": completion_counts["ineligible"],
        "routed_candidate_ids": list(result.routed_candidate_ids),
    }
    if any(manifest.get(key) != value for key, value in expected_counts.items()):
        raise ValueError("Routing artifact counts or identifiers do not reconcile")
    if _routing_identity(candidate_set, result) != routing_id:
        raise ValueError("Routing artifact deterministic identity does not reconcile")
    return result
