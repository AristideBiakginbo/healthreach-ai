"""Study-area-scoped services for persisted cell-level priority screening."""

import json
import math
import re
from pathlib import Path
from typing import cast

import geopandas as gpd
import numpy as np

from app.data_engineering.catalog import list_study_areas
from app.data_engineering.storage import study_area_directory
from app.equity.indicators import (
    DEFAULT_THRESHOLDS_MINUTES,
    summarize_sensitivity,
    summarize_threshold,
)
from app.equity.schemas import (
    ComponentPopulation,
    EquityCellInput,
    EquityStatus,
    PopulationComponent,
)
from app.geospatial.service import (
    assess_accessibility_provenance,
    source_checksums,
)

STUDY_AREA_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,119}$")
REQUIRED_CELL_COLUMNS = {
    "cell_id",
    "study_area_id",
    "analysis_id",
    "population",
    "reachability_status",
    "snapping_status",
    "total_travel_time_s",
    "geometry",
}


def _validate_id(study_area_id: str) -> dict[str, object] | None:
    if not STUDY_AREA_PATTERN.fullmatch(study_area_id):
        return {
            "status": EquityStatus.INVALID_INPUT.value,
            "study_area_id": study_area_id,
            "reason": "study_area_id has an invalid format.",
        }
    if not any(area.study_area_id == study_area_id for area in list_study_areas()):
        return {
            "status": EquityStatus.UNAVAILABLE.value,
            "study_area_id": study_area_id,
            "reason": "No configured study area matches this identifier.",
        }
    return None


def _paths(study_area_id: str) -> tuple[Path, Path, Path]:
    directory = study_area_directory(study_area_id)
    return (
        directory,
        directory / "accessibility-analysis.json",
        directory / "accessibility-cells.parquet",
    )


def _read_metadata(path: Path) -> dict[str, object] | None:
    if not path.is_file():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return payload if isinstance(payload, dict) else None


def _read_cell_frame(path: Path) -> gpd.GeoDataFrame:
    frame = gpd.read_parquet(path)
    missing_columns = REQUIRED_CELL_COLUMNS - set(frame.columns)
    if missing_columns:
        raise ValueError(
            "Cell-level results are missing required fields: " + ", ".join(sorted(missing_columns))
        )
    return frame


def get_equity_status(study_area_id: str) -> dict[str, object]:
    """Report source and persisted-analysis readiness without running routing."""

    invalid = _validate_id(study_area_id)
    if invalid is not None:
        return invalid

    directory, metadata_path, cells_path = _paths(study_area_id)
    required = (
        "administrative.geojson",
        "facilities.geojson",
        "roads.graphml",
    )
    missing = [name for name in required if not (directory / name).is_file()]
    if not (
        (directory / "population.tif").is_file() or (directory / "population.geojson").is_file()
    ):
        missing.append("population raster or GeoJSON")
    if missing:
        return {
            "status": EquityStatus.UNAVAILABLE.value,
            "study_area_id": study_area_id,
            "reason": f"Required source data is unavailable: {', '.join(missing)}.",
        }
    metadata = _read_metadata(metadata_path)
    if metadata is None or not cells_path.is_file():
        return {
            "status": EquityStatus.INSUFFICIENT_DATA.value,
            "study_area_id": study_area_id,
            "reason": "Run the accessibility analysis to persist cell-level results.",
        }
    try:
        frame = _read_cell_frame(cells_path)
    except (OSError, ValueError):
        return {
            "status": EquityStatus.INSUFFICIENT_DATA.value,
            "study_area_id": study_area_id,
            "reason": "Persisted cell-level results are incomplete or unreadable.",
        }

    saved_checksums = metadata.get("dataset_checksums")
    current_checksums = source_checksums(directory)
    if not isinstance(saved_checksums, dict) or saved_checksums != current_checksums:
        return {
            "status": EquityStatus.INSUFFICIENT_DATA.value,
            "study_area_id": study_area_id,
            "reason": (
                "Source datasets changed since this accessibility analysis; "
                "rerun it before using the screening results."
            ),
        }
    provenance = assess_accessibility_provenance(
        directory,
        metadata=metadata,
        current_checksums=current_checksums,
        study_area_id=study_area_id,
    )
    if not provenance.is_current:
        return {
            "status": EquityStatus.INSUFFICIENT_DATA.value,
            "study_area_id": study_area_id,
            "reason": (
                "Accessibility inputs are stale or their configuration provenance "
                f"cannot be verified: {provenance.reason}"
            ),
            "fingerprint_schema": provenance.fingerprint_schema,
            "result_fingerprint_status": provenance.result_fingerprint_status,
        }

    population_values = frame["population"].to_numpy(dtype=float)
    invalid_population_count = int(
        ((population_values < 0) | (~np.isfinite(population_values))).sum()
    )
    if invalid_population_count:
        return {
            "status": EquityStatus.INSUFFICIENT_DATA.value,
            "study_area_id": study_area_id,
            "reason": "Persisted cell population values include invalid entries.",
            "invalid_population_cell_count": invalid_population_count,
        }
    cell_ids = frame["cell_id"]
    if (
        cell_ids.isna().any()
        or cell_ids.astype(str).str.strip().eq("").any()
        or cell_ids.astype(str).duplicated().any()
    ):
        return {
            "status": EquityStatus.INSUFFICIENT_DATA.value,
            "study_area_id": study_area_id,
            "reason": "Persisted demand-cell identifiers are missing or duplicated.",
        }
    analysis_id = metadata.get("analysis_id")
    row_analysis_ids = set(frame["analysis_id"].dropna().astype(str).unique())
    row_study_area_ids = set(frame["study_area_id"].dropna().astype(str).unique())
    if (
        not isinstance(analysis_id, str)
        or row_analysis_ids != {analysis_id}
        or row_study_area_ids != {study_area_id}
    ):
        return {
            "status": EquityStatus.INSUFFICIENT_DATA.value,
            "study_area_id": study_area_id,
            "reason": "Persisted cells do not match their analysis or study-area metadata.",
        }
    population_total = float(frame["population"].sum())
    facility_count_value = metadata.get("selected_mapped_facility_count", 0)
    mapped_facility_count = facility_count_value if isinstance(facility_count_value, int) else 0
    invalid_geometry_count = int((~frame.geometry.is_valid | frame.geometry.is_empty).sum())
    if population_total <= 0 or frame.empty or mapped_facility_count <= 0:
        return {
            "status": EquityStatus.INSUFFICIENT_DATA.value,
            "study_area_id": study_area_id,
            "reason": (
                "A positive eligible population and at least one selected "
                "mapped facility are required."
            ),
            "eligible_population": population_total,
            "cell_count": len(frame),
            "selected_mapped_facility_count": mapped_facility_count,
        }
    if invalid_geometry_count:
        return {
            "status": EquityStatus.INSUFFICIENT_DATA.value,
            "study_area_id": study_area_id,
            "reason": "Some persisted demand-cell geometries are invalid.",
            "invalid_geometry_count": invalid_geometry_count,
        }
    valid_snap_states = {"snapped", "beyond_maximum", "invalid", "no_node"}
    invalid_result_state_count = 0
    for row in frame.itertuples():
        reachability = str(row.reachability_status)
        snapping = str(row.snapping_status)
        travel_time = row.total_travel_time_s
        has_travel_time = (
            travel_time is not None and math.isfinite(float(travel_time))
        )
        if snapping not in valid_snap_states:
            invalid_result_state_count += 1
        elif reachability == "reachable":
            invalid_result_state_count += int(
                snapping != "snapped"
                or not has_travel_time
                or float(travel_time) < 0
            )
        elif reachability == "unreachable":
            invalid_result_state_count += int(
                snapping != "snapped" or has_travel_time
            )
        elif reachability == "unsnapped":
            invalid_result_state_count += int(
                snapping == "snapped" or has_travel_time
            )
        else:
            invalid_result_state_count += 1
    if invalid_result_state_count:
        return {
            "status": EquityStatus.INSUFFICIENT_DATA.value,
            "study_area_id": study_area_id,
            "reason": "Persisted reachability or snapping states are inconsistent.",
            "invalid_result_state_count": invalid_result_state_count,
        }

    administrative_unit_count = metadata.get("administrative_unit_count")
    comparison_status = (
        EquityStatus.UNAVAILABLE.value
        if administrative_unit_count == 1
        else EquityStatus.INSUFFICIENT_DATA.value
    )
    return {
        "status": EquityStatus.READY.value,
        "study_area_id": study_area_id,
        "spatial_unit_type": metadata.get("spatial_unit_type"),
        "cell_count": len(frame),
        "eligible_population": population_total,
        "selected_mapped_facility_count": mapped_facility_count,
        "analysis_id": metadata.get("analysis_id"),
        "created_at": metadata.get("created_at"),
        "data_classification": metadata.get("data_classification"),
        "fingerprint_schema": provenance.fingerprint_schema,
        "result_fingerprint_status": provenance.result_fingerprint_status,
        "population_quality": metadata.get("population_quality", {}),
        "administrative_unit_count": administrative_unit_count,
        "administrative_ranking_status": comparison_status,
        "administrative_ranking_reason": (
            "Only one administrative polygon is available; between-area "
            "ranking statistics cannot be calculated."
            if administrative_unit_count == 1
            else "Comparable administrative units are not currently available."
        ),
    }


def _cell_inputs(frame: gpd.GeoDataFrame) -> list[EquityCellInput]:
    records: list[EquityCellInput] = []
    for row in frame.itertuples():
        population = float(row.population)
        if not math.isfinite(population) or population < 0:
            raise ValueError(f"Invalid population value for cell {row.cell_id}")
        travel_time = row.total_travel_time_s
        records.append(
            EquityCellInput(
                cell_id=str(row.cell_id),
                population=population,
                reachability_status=str(row.reachability_status),
                travel_time_s=(
                    float(travel_time)
                    if travel_time is not None and math.isfinite(float(travel_time))
                    else None
                ),
            )
        )
    return records


def _load_ready_frame(
    study_area_id: str,
) -> tuple[
    dict[str, object] | None,
    dict[str, object] | None,
    gpd.GeoDataFrame | None,
]:
    status = get_equity_status(study_area_id)
    if status["status"] != EquityStatus.READY.value:
        return status, None, None
    _, metadata_path, cells_path = _paths(study_area_id)
    metadata = _read_metadata(metadata_path)
    if metadata is None:
        return (
            {
                "status": EquityStatus.INSUFFICIENT_DATA.value,
                "study_area_id": study_area_id,
                "reason": "Accessibility analysis metadata is unreadable.",
            },
            None,
            None,
        )
    try:
        frame = _read_cell_frame(cells_path)
    except (OSError, ValueError):
        return (
            {
                "status": EquityStatus.INSUFFICIENT_DATA.value,
                "study_area_id": study_area_id,
                "reason": "Persisted cell-level results are unreadable.",
            },
            None,
            None,
        )
    return status, metadata, frame


def get_equity_summary(study_area_id: str) -> dict[str, object]:
    """Return all threshold summaries and explicit spatial-unit limitations."""

    status, metadata, frame = _load_ready_frame(study_area_id)
    if status is not None and status["status"] != EquityStatus.READY.value:
        return status
    if metadata is None or frame is None:
        return {
            "status": EquityStatus.INSUFFICIENT_DATA.value,
            "study_area_id": study_area_id,
            "reason": "Cell-level analysis data is unavailable.",
        }
    try:
        summaries = summarize_sensitivity(
            _cell_inputs(frame),
            DEFAULT_THRESHOLDS_MINUTES,
        )
    except (TypeError, ValueError, ArithmeticError) as error:
        return {
            "status": EquityStatus.INSUFFICIENT_DATA.value,
            "study_area_id": study_area_id,
            "reason": str(error),
        }
    return {
        "status": EquityStatus.READY.value,
        "study_area_id": study_area_id,
        "analysis_id": metadata.get("analysis_id"),
        "created_at": metadata.get("created_at"),
        "spatial_unit_type": metadata.get("spatial_unit_type"),
        "unit_count": len(frame),
        "eligible_population": float(frame["population"].sum()),
        "priority_definition": ("Population not demonstrated within modeled threshold"),
        "methodology": {
            "coverage": (
                "100 * population modeled reachable within threshold / "
                "total eligible modeled population"
            ),
            "priority_score": "100 - coverage percentage",
            "thresholds_minutes": list(DEFAULT_THRESHOLDS_MINUTES),
            "category_interpretation": (
                "Network-unreachable and unsnapped population is not "
                "demonstrated as covered; these components remain separate."
            ),
        },
        "thresholds": [item.model_dump(mode="json") for item in summaries],
        "data_quality": metadata.get("population_quality", {}),
        "administrative_comparison": {
            "status": (
                EquityStatus.UNAVAILABLE.value
                if metadata.get("administrative_unit_count") == 1
                else EquityStatus.INSUFFICIENT_DATA.value
            ),
            "available_unit_count": metadata.get("administrative_unit_count"),
            "reason": (
                "The administrative boundary contains only one polygon; "
                "cell-level screening is not an administrative-area ranking."
            ),
        },
        "limitations": metadata.get("limitations", []),
    }


def get_equity_sensitivity(study_area_id: str) -> dict[str, object]:
    """Return threshold sensitivity and whether administrative ranks are possible."""

    summary = get_equity_summary(study_area_id)
    if summary["status"] != EquityStatus.READY.value:
        return summary
    administrative_comparison = cast(
        dict[str, object],
        summary["administrative_comparison"],
    )
    return {
        "status": EquityStatus.READY.value,
        "study_area_id": study_area_id,
        "threshold_scenarios": summary["thresholds"],
        "administrative_ranking": {
            "status": administrative_comparison["status"],
            "reason": administrative_comparison["reason"],
            "rank_correlation": None,
            "top_priority_overlap_percent": None,
            "population_exposure_change": None,
        },
        "interpretation": (
            "Threshold sensitivity compares modeled coverage only. No "
            "administrative ranking or robustness claim is available for "
            "a single polygon."
        ),
    }


def get_equity_results(
    study_area_id: str,
    threshold_minutes: int,
    offset: int = 0,
    limit: int = 200,
) -> dict[str, object]:
    """Return paginated cell-level screening features for map and table clients."""

    if threshold_minutes not in DEFAULT_THRESHOLDS_MINUTES:
        return {
            "status": EquityStatus.INVALID_INPUT.value,
            "study_area_id": study_area_id,
            "reason": "threshold_minutes must be one of the six supported thresholds.",
        }
    if offset < 0 or limit < 1 or limit > 1000:
        return {
            "status": EquityStatus.INVALID_INPUT.value,
            "study_area_id": study_area_id,
            "reason": "offset must be nonnegative and limit must be between 1 and 1000.",
        }
    status, metadata, frame = _load_ready_frame(study_area_id)
    if status is not None and status["status"] != EquityStatus.READY.value:
        return status
    if metadata is None or frame is None:
        return {
            "status": EquityStatus.INSUFFICIENT_DATA.value,
            "study_area_id": study_area_id,
            "reason": "Cell-level analysis data is unavailable.",
        }
    frame = frame.sort_values("cell_id").iloc[offset : offset + limit]
    status_summary = get_equity_status(study_area_id)
    total_value = status_summary.get("cell_count", 0)
    total = total_value if isinstance(total_value, int) else 0
    features: list[dict[str, object]] = []
    for row in frame.itertuples():
        cell = EquityCellInput(
            cell_id=str(row.cell_id),
            population=float(row.population),
            reachability_status=str(row.reachability_status),
            travel_time_s=(
                float(row.total_travel_time_s)
                if row.total_travel_time_s is not None
                and math.isfinite(float(row.total_travel_time_s))
                else None
            ),
        )
        screening = summarize_threshold([cell], threshold_minutes)
        features.append(
            {
                "type": "Feature",
                "id": str(row.cell_id),
                "geometry": row.geometry.__geo_interface__,
                "properties": {
                    "cell_id": str(row.cell_id),
                    "population": float(row.population),
                    "travel_time_s": (
                        float(row.total_travel_time_s)
                        if row.total_travel_time_s is not None
                        and math.isfinite(float(row.total_travel_time_s))
                        else None
                    ),
                    "reachability_status": str(row.reachability_status),
                    "snapping_status": str(row.snapping_status),
                    "snapping_distance_m": (
                        float(row.snapping_distance_m)
                        if row.snapping_distance_m is not None
                        and math.isfinite(float(row.snapping_distance_m))
                        else None
                    ),
                    "nearest_facility_id": (
                        str(row.nearest_facility_id)
                        if row.nearest_facility_id is not None
                        else None
                    ),
                    "component": _component_for_status(
                        screening.components,
                    ),
                    "priority_score": screening.priority_score,
                    "priority_label": screening.priority_label,
                },
            }
        )
    return {
        "status": EquityStatus.READY.value,
        "study_area_id": study_area_id,
        "analysis_id": metadata.get("analysis_id"),
        "threshold_minutes": threshold_minutes,
        "offset": offset,
        "limit": limit,
        "total": total,
        "features": features,
    }


def _component_for_status(
    components: dict[PopulationComponent, ComponentPopulation],
) -> str:
    for component, value in components.items():
        if value.population > 0:
            return component.value
    return "observed_zero"
