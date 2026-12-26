"""API and map-data adapters for the Resource Planning page."""

import json
import logging
import math
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode

import geopandas as gpd
from nicegui import ui

from app.api.schemas import (
    OptimizationBaselineMetadata,
    OptimizationCandidateSetMetadata,
    OptimizationExecutionResponse,
    OptimizationInputsResponse,
    OptimizationRoutingMetadata,
    OptimizationScenarioRequest,
    OptimizationScenarioValidationResponse,
)
from app.data_engineering.schemas import DatasetCatalogRecord
from app.data_engineering.storage import study_area_directory
from app.domain.study_area import StudyArea
from app.optimization.schemas import MCLPSolution

logger = logging.getLogger(__name__)


class ResourcePlanningApiError(RuntimeError):
    """A safe, user-presentable error returned by the optimization API."""

    def __init__(self, status_code: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message


@dataclass(frozen=True)
class ResourceMapData:
    boundary: dict[str, object] | None
    mapped_facilities: dict[str, object]
    center: tuple[float, float] | None
    mapped_facility_count: int
    facility_types: tuple[str, ...]


_ERROR_MESSAGES = {
    "incompatible_threshold": (
        "The travel-time threshold is below the minimum supported by this candidate set."
    ),
    "incomplete_routing": (
        "Routing is incomplete for this candidate set. Select a complete routing relation."
    ),
    "provenance_mismatch": ("The selected artifacts do not share compatible provenance."),
    "missing_artifact": "One or more selected optimization inputs are unavailable.",
    "corrupted_solution": "This persisted solution failed its integrity checks.",
    "source_artifact_missing": "A source artifact for this solution is no longer available.",
    "solver_failure": "The optimization solver did not complete.",
    "persistence_failure": "The solution could not be saved.",
    "study_area_not_found": "The selected study area is no longer available.",
}


def _decode_api_response(response: Any) -> Any:
    if not isinstance(response, dict):
        raise ResourcePlanningApiError(
            502,
            "invalid_api_response",
            "The application API returned an unreadable response.",
        )
    status_code = response.get("status")
    body = response.get("body")
    if not isinstance(status_code, int):
        raise ResourcePlanningApiError(
            502,
            "invalid_api_response",
            "The application API returned an unreadable response.",
        )
    if 200 <= status_code < 300:
        return body

    detail = body.get("detail") if isinstance(body, dict) else None
    code = detail.get("code") if isinstance(detail, dict) else None
    safe_code = code if isinstance(code, str) else "api_error"
    message = _ERROR_MESSAGES.get(
        safe_code,
        (
            "Review the selected inputs and scenario parameters."
            if status_code == 422
            else "The request could not be completed. Try again or choose different inputs."
        ),
    )
    raise ResourcePlanningApiError(status_code, safe_code, message)


async def request_api(
    method: str,
    path: str,
    payload: dict[str, object] | None = None,
) -> Any:
    """Call the same-origin FastAPI route from the user's browser session."""

    request_options: dict[str, Any] = {
        "method": method,
        "headers": {"Accept": "application/json"},
    }
    if payload is not None:
        request_options["headers"]["Content-Type"] = "application/json"
    options_json = json.dumps(request_options)
    script = (
        "const options = "
        + options_json
        + ";"
        + (
            "const csrf = document.cookie.split('; ').find(row => "
            "row.startsWith('healthreach_csrf='))?.split('=')[1] || '';"
            "if (options.method !== 'GET') options.headers['X-CSRF-Token'] = csrf;"
        )
        + (f"options.body = JSON.stringify({json.dumps(payload)});" if payload is not None else "")
        + "const response = await fetch("
        + json.dumps(path)
        + ", options);"
        + "const text = await response.text();"
        + "let body;"
        + "try { body = JSON.parse(text); } catch { body = {}; }"
        + "return {status: response.status, body};"
    )
    try:
        response = await ui.run_javascript(script, timeout=60.0)
    except Exception as error:
        logger.exception("Resource Planning API request failed")
        raise ResourcePlanningApiError(
            503,
            "api_unavailable",
            "The application API could not be reached. Check the connection and try again.",
        ) from error
    return _decode_api_response(response)


async def get_study_areas() -> list[StudyArea]:
    result = await request_api("GET", "/api/study-areas")
    if not isinstance(result, list):
        raise ResourcePlanningApiError(
            502,
            "invalid_api_response",
            "The study-area service returned an unexpected response.",
        )
    return [StudyArea.model_validate(item) for item in result]


async def get_optimization_inputs(study_area_id: str) -> OptimizationInputsResponse:
    query = urlencode({"study_area_id": study_area_id})
    result = await request_api("GET", f"/api/optimization/inputs?{query}")
    return OptimizationInputsResponse.model_validate(result)


async def get_data_classification(study_area_id: str) -> str:
    query = urlencode({"study_area_id": study_area_id})
    result = await request_api("GET", f"/api/data/catalog?{query}")
    if not isinstance(result, list):
        raise ResourcePlanningApiError(
            502,
            "invalid_api_response",
            "The data catalog returned an unexpected response.",
        )
    records = [DatasetCatalogRecord.model_validate(item) for item in result]
    classifications = {record.classification.value for record in records}
    if len(classifications) == 1:
        return next(iter(classifications))
    if classifications:
        return "mixed real and synthetic"
    return "classification unavailable"


def compatible_baselines(
    inputs: OptimizationInputsResponse,
) -> tuple[OptimizationBaselineMetadata, ...]:
    return tuple(baseline for baseline in inputs.baselines if baseline.compatible)


def compatible_candidate_sets(
    baseline: OptimizationBaselineMetadata | None,
) -> tuple[OptimizationCandidateSetMetadata, ...]:
    if baseline is None:
        return ()
    return tuple(candidate for candidate in baseline.candidate_sets if candidate.compatible)


def compatible_routing_relations(
    candidate_set: OptimizationCandidateSetMetadata | None,
) -> tuple[OptimizationRoutingMetadata, ...]:
    if candidate_set is None:
        return ()
    return tuple(route for route in candidate_set.routing_relations if route.compatible)


def make_scenario_request(
    study_area_id: str,
    baseline_id: str,
    candidate_set_id: str,
    routing_relation_id: str,
    p_value: object,
    threshold_value: object,
    minimum_threshold_seconds: float,
) -> OptimizationScenarioRequest:
    if isinstance(p_value, bool) or not isinstance(p_value, (int, float)):
        raise ValueError("Number of hypothetical sites must be a positive whole number.")
    if not math.isfinite(float(p_value)) or not float(p_value).is_integer() or p_value < 1:
        raise ValueError("Number of hypothetical sites must be a positive whole number.")
    if isinstance(threshold_value, bool) or not isinstance(threshold_value, (int, float)):
        raise ValueError("Travel-time threshold must be a finite number.")
    if not math.isfinite(float(threshold_value)):
        raise ValueError("Travel-time threshold must be a finite number.")
    if float(threshold_value) < minimum_threshold_seconds:
        raise ValueError(
            f"Travel-time threshold must be at least {minimum_threshold_seconds:g} seconds."
        )
    return OptimizationScenarioRequest(
        study_area_id=study_area_id,
        baseline_id=baseline_id,
        candidate_set_id=candidate_set_id,
        routing_relation_id=routing_relation_id,
        p=int(p_value),
        threshold_seconds=float(threshold_value),
    )


async def validate_scenario(
    request: OptimizationScenarioRequest,
) -> OptimizationScenarioValidationResponse:
    result = await request_api(
        "POST",
        "/api/optimization/validate",
        request.model_dump(mode="json"),
    )
    return OptimizationScenarioValidationResponse.model_validate(result)


async def solve_scenario(
    request: OptimizationScenarioRequest,
) -> OptimizationExecutionResponse:
    result = await request_api(
        "POST",
        "/api/optimization/solve",
        request.model_dump(mode="json"),
    )
    return OptimizationExecutionResponse.model_validate(result)


async def retrieve_solution(
    study_area_id: str,
    solution_id: str,
) -> MCLPSolution:
    query = urlencode({"study_area_id": study_area_id})
    result = await request_api(
        "GET",
        f"/api/optimization/solutions/{solution_id}?{query}",
    )
    return MCLPSolution.model_validate(result)


def load_resource_map_data(
    study_area_id: str,
    selected_sites: tuple[tuple[float, float], ...] = (),
    facility_types: tuple[str, ...] | None = None,
) -> ResourceMapData:
    """Read only validated local boundary/facility geometry; missing layers stay unavailable."""

    boundary: dict[str, object] | None = None
    facilities: dict[str, object] = {"type": "FeatureCollection", "features": []}
    center: tuple[float, float] | None = None
    facility_count = 0
    try:
        directory = study_area_directory(study_area_id)
    except (OSError, ValueError):
        logger.exception("Resource Planning study-area map directory is unavailable")
        if selected_sites:
            center = (
                sum(latitude for latitude, _ in selected_sites) / len(selected_sites),
                sum(longitude for _, longitude in selected_sites) / len(selected_sites),
            )
        return ResourceMapData(boundary, facilities, center, facility_count, ())

    boundary_path = directory / "administrative.geojson"
    if boundary_path.is_file():
        try:
            boundary_frame = gpd.read_file(boundary_path)
            if boundary_frame.crs is None:
                raise ValueError("Study-area boundary has no coordinate reference system")
            boundary_frame = boundary_frame.to_crs("EPSG:4326")
            features = [
                {
                    "type": "Feature",
                    "geometry": geometry.__geo_interface__,
                    "properties": {},
                }
                for geometry in boundary_frame.geometry
                if geometry is not None and not geometry.is_empty
            ]
            if features:
                boundary = {"type": "FeatureCollection", "features": features}
                centroid = boundary_frame.geometry.union_all().centroid
                if not centroid.is_empty:
                    center = (float(centroid.y), float(centroid.x))
        except Exception:
            logger.exception("Resource Planning boundary map layer is unavailable")

    facilities_path = directory / "facilities.geojson"
    if facilities_path.is_file():
        try:
            facility_frame = gpd.read_file(facilities_path)
            if facility_frame.crs is None:
                raise ValueError("Facility data has no coordinate reference system")
            facility_frame = facility_frame.to_crs("EPSG:4326")
            if facility_types is not None:
                if "facility_type" not in facility_frame.columns:
                    raise ValueError("Facility data does not expose its facility type")
                allowed_types = {value.strip().casefold() for value in facility_types}
                facility_frame = facility_frame[
                    facility_frame["facility_type"]
                    .astype(str)
                    .str.strip()
                    .str.casefold()
                    .isin(allowed_types)
                ]
            feature_list: list[dict[str, object]] = []
            facility_coordinates: list[tuple[float, float]] = []
            for geometry in facility_frame.geometry:
                if geometry is None or geometry.is_empty:
                    continue
                point = geometry if geometry.geom_type == "Point" else geometry.centroid
                if point.is_empty:
                    continue
                longitude, latitude = float(point.x), float(point.y)
                if not (-180 <= longitude <= 180 and -90 <= latitude <= 90):
                    continue
                feature_list.append(
                    {
                        "type": "Feature",
                        "geometry": point.__geo_interface__,
                        "properties": {"category": "mapped_facility"},
                    }
                )
                facility_coordinates.append((latitude, longitude))
            facilities = {"type": "FeatureCollection", "features": feature_list}
            facility_count = len(feature_list)
            if center is None and facility_coordinates:
                center = (
                    sum(latitude for latitude, _ in facility_coordinates)
                    / len(facility_coordinates),
                    sum(longitude for _, longitude in facility_coordinates)
                    / len(facility_coordinates),
                )
        except Exception:
            logger.exception("Resource Planning facility map layer is unavailable")

    if center is None and selected_sites:
        center = (
            sum(latitude for latitude, _ in selected_sites) / len(selected_sites),
            sum(longitude for _, longitude in selected_sites) / len(selected_sites),
        )

    return ResourceMapData(
        boundary=boundary,
        mapped_facilities=facilities,
        center=center,
        mapped_facility_count=facility_count,
        facility_types=facility_types or (),
    )


def selected_site_feature_collection(
    selected_sites: tuple[tuple[str, float, float], ...],
) -> dict[str, object]:
    return {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "geometry": {
                    "type": "Point",
                    "coordinates": [longitude, latitude],
                },
                "properties": {
                    "category": "hypothetical_selected_site",
                    "candidate_id": candidate_id,
                },
            }
            for candidate_id, longitude, latitude in selected_sites
        ],
    }


def json_for_map(value: dict[str, object]) -> str:
    return json.dumps(value, separators=(",", ":"), allow_nan=False).replace("<", "\\u003c")
