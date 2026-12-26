"""Read-only data preparation and compatibility checks for the Health Intelligence Map.

Reuses existing catalog, geospatial provenance, equity indicator, and optimization
solution loaders without loading road graphs or executing analytical pipelines.
"""

from __future__ import annotations

import hashlib
import html
import json
import logging
import math
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Any, cast

import geopandas as gpd
import numpy as np
from shapely.errors import GEOSException

from app.data_engineering.catalog import list_catalog, list_study_areas
from app.data_engineering.classification import study_area_classifications
from app.data_engineering.schemas import DataClassification, DatasetCatalogRecord
from app.data_engineering.storage import study_area_directory
from app.domain.study_area import StudyArea
from app.equity.indicators import summarize_threshold
from app.equity.schemas import EquityCellInput, EquityStatus, PopulationComponent
from app.geospatial.configuration import (
    AccessibilityConfiguration,
    resolve_accessibility_configuration,
)
from app.geospatial.evidence import AccessibilityEvidence, load_accessibility_evidence
from app.geospatial.service import (
    AccessibilityProvenanceAssessment,
    assess_accessibility_provenance,
    authoritative_road_graph_crs,
    source_checksums,
)
from app.optimization.schemas import MCLPSolution
from app.optimization.solution_storage import load_mclp_solution
from app.ui.resource_planning_service import (
    json_for_map,
    selected_site_feature_collection,
)
from app.ui.study_area_selection import study_area_classification_label

logger = logging.getLogger(__name__)

# Color tokens aligned with docs/design-system.md.
COLOR_BOUNDARY = "#134E4A"
COLOR_FACILITY_HOSPITAL = "#1D4ED8"
COLOR_FACILITY_CLINIC = "#2563EB"
COLOR_FACILITY_DOCTOR = "#3B82F6"
COLOR_FACILITY_OTHER = "#1E40AF"
COLOR_CANDIDATE_SITE = "#D97706"

TRAVEL_TIME_BANDS: tuple[tuple[str, str, str], ...] = (
    ("0-15", "0–15 min", "#0F766E"),
    ("15-30", "15–30 min", "#14B8A6"),
    ("30-45", "30–45 min", "#5EEAD4"),
    ("45-60", "45–60 min", "#FCD34D"),
    ("60-90", "60–90 min", "#F59E0B"),
    ("90-120", "90–120 min", "#D97706"),
    ("over-120", ">120 min", "#B45309"),
    ("unreachable", "Network-unreachable", "#64748B"),
    ("unsnapped", "Unsnapped", "#94A3B8"),
)
TRAVEL_TIME_COLORS: dict[str, str] = {key: color for key, _, color in TRAVEL_TIME_BANDS}

PRIORITY_COMPONENT_META: tuple[tuple[str, str, str], ...] = (
    (
        PopulationComponent.REACHABLE_WITHIN_THRESHOLD.value,
        "Reachable within threshold",
        "#0F766E",
    ),
    (
        PopulationComponent.REACHABLE_BEYOND_THRESHOLD.value,
        "Reachable beyond threshold",
        "#D97706",
    ),
    (
        PopulationComponent.NETWORK_UNREACHABLE.value,
        "Network-unreachable",
        "#64748B",
    ),
    (
        PopulationComponent.UNSNAPPED.value,
        "Unsnapped or unconnected",
        "#94A3B8",
    ),
)
PRIORITY_COLORS: dict[str, str] = {key: color for key, _, color in PRIORITY_COMPONENT_META}

POPULATION_COLORS: tuple[str, ...] = (
    "#CCFBF1",
    "#5EEAD4",
    "#14B8A6",
    "#0F766E",
    "#134E4A",
)

LAYER_IDS: tuple[str, ...] = (
    "boundary",
    "population",
    "facilities",
    "accessibility",
    "priority",
    "optimization",
)

_REQUIRED_CELL_COLUMNS = {
    "cell_id",
    "study_area_id",
    "analysis_id",
    "population",
    "snapping_status",
    "reachability_status",
    "total_travel_time_s",
    "geometry",
}


class LayerStatus(StrEnum):
    """Availability and provenance state for a single map layer."""

    AVAILABLE = "available"
    STALE = "stale"
    UNAVAILABLE = "unavailable"
    INCOMPATIBLE = "incompatible"


@dataclass(frozen=True)
class LegendBin:
    """One discrete color swatch rendered in the dynamic map legend."""

    label: str
    color: str


@dataclass(frozen=True)
class MapLayerMeta:
    """Metadata, provenance, and visibility defaults for one map layer."""

    layer_id: str
    label: str
    status: LayerStatus
    default_visible: bool
    feature_count: int = 0
    provenance: str = ""
    analysis_date: str | None = None
    note: str = ""
    is_historical: bool = False
    is_hypothetical: bool = False
    legend_bins: tuple[LegendBin, ...] = ()

    @property
    def can_display(self) -> bool:
        return self.status == LayerStatus.AVAILABLE and self.feature_count > 0


@dataclass(frozen=True)
class OptimizationSolutionSummary:
    """Compatibility metadata for a persisted MCLP solution artifact."""

    solution_id: str
    baseline_id: str
    candidate_set_id: str
    routing_relation_id: str
    p: int
    selected_site_count: int
    threshold_seconds: float
    newly_covered_population: float
    created_at: str | None
    compatible: bool
    is_historical: bool
    status_note: str
    solution: MCLPSolution | None = None

    @property
    def display_label(self) -> str:
        threshold_min = self.threshold_seconds / 60.0
        tag = "Historical baseline" if self.is_historical else "Current baseline"
        if not self.compatible:
            tag = "Incompatible"
        return (
            f"{self.solution_id[:8]} · p={self.p} · {threshold_min:g} min · "
            f"{self.selected_site_count} site(s) · {tag}"
        )


@dataclass(frozen=True)
class HealthMapBundle:
    """All lightweight GeoJSON layers, KPIs, and provenance for one study area."""

    study_area: StudyArea
    classification_label: str
    classification_kind: str
    center: tuple[float, float] | None
    bounds: tuple[tuple[float, float], tuple[float, float]] | None
    layers: dict[str, MapLayerMeta]
    geojson: dict[str, dict[str, object]]
    thresholds_minutes: tuple[int, ...] = ()
    selected_threshold_minutes: int | None = None
    accessibility_status: LayerStatus = LayerStatus.UNAVAILABLE
    accessibility_analysis_id: str | None = None
    accessibility_created_at: str | None = None
    accessibility_algorithm_version: str | None = None
    accessibility_facility_types: tuple[str, ...] = ()
    accessibility_dataset_fingerprint: str | None = None
    accessibility_configuration_fingerprint: str | None = None
    accessibility_result_fingerprint: str | None = None
    accessibility_travel_mode: str | None = None
    accessibility_connector_speed_mps: float | None = None
    accessibility_note: str = ""
    modeled_population_total: float | None = None
    population_reference_year: int | None = None
    population_source_label: str = ""
    facility_type_counts: dict[str, int] = field(default_factory=dict)
    priority_status: LayerStatus = LayerStatus.UNAVAILABLE
    priority_coverage_percent: float | None = None
    priority_score_percent: float | None = None
    priority_component_populations: dict[str, float] = field(default_factory=dict)
    priority_note: str = ""
    optimization_solutions: tuple[OptimizationSolutionSummary, ...] = ()
    incompatible_solution_count: int = 0
    selected_solution_id: str | None = None
    limitations: tuple[str, ...] = ()
    provenance_items: tuple[tuple[str, str], ...] = ()
    accessibility_evidence: AccessibilityEvidence | None = None

    @property
    def has_map_geometry(self) -> bool:
        return self.center is not None and any(
            meta.can_display for meta in self.layers.values()
        )


def _classification_kind(
    study_area_id: str,
    records: tuple[DatasetCatalogRecord, ...],
) -> str:
    classifications = study_area_classifications(study_area_id, records)
    if classifications == {DataClassification.REAL}:
        return "real"
    if classifications == {DataClassification.SYNTHETIC}:
        return "synthetic"
    if classifications == {DataClassification.REAL, DataClassification.SYNTHETIC}:
        return "mixed"
    return "unknown"


def _facility_color(facility_type: str) -> str:
    normalized = facility_type.strip().casefold()
    if normalized == "hospital":
        return COLOR_FACILITY_HOSPITAL
    if normalized == "clinic":
        return COLOR_FACILITY_CLINIC
    if normalized in {"doctor", "doctors", "physician"}:
        return COLOR_FACILITY_DOCTOR
    return COLOR_FACILITY_OTHER


def _travel_time_band(reachability_status: str, travel_time_s: float | None) -> str:
    if reachability_status == "unreachable":
        return "unreachable"
    if reachability_status != "reachable" or travel_time_s is None or not math.isfinite(
        travel_time_s
    ):
        return "unsnapped"
    minutes = travel_time_s / 60.0
    if minutes <= 15.0:
        return "0-15"
    if minutes <= 30.0:
        return "15-30"
    if minutes <= 45.0:
        return "30-45"
    if minutes <= 60.0:
        return "45-60"
    if minutes <= 90.0:
        return "60-90"
    if minutes <= 120.0:
        return "90-120"
    return "over-120"


def _compute_population_bins(values: list[float]) -> tuple[list[float], tuple[LegendBin, ...]]:
    """Derive sequential legend edges from actual persisted positive values."""

    positives = sorted(v for v in values if math.isfinite(v) and v > 0)
    if not positives:
        return [], ()
    if positives[0] == positives[-1]:
        label = f"{positives[0]:,.1f}"
        return [positives[0]], (LegendBin(label, POPULATION_COLORS[2]),)

    raw_edges = np.quantile(positives, [0.2, 0.4, 0.6, 0.8]).tolist()
    edges: list[float] = []
    for edge in raw_edges:
        val = float(edge)
        if not edges or val > edges[-1]:
            edges.append(val)
    bins: list[LegendBin] = []
    lower = positives[0]
    for index, edge in enumerate(edges):
        color = POPULATION_COLORS[min(index, len(POPULATION_COLORS) - 1)]
        bins.append(LegendBin(f"{lower:,.0f}–{edge:,.0f}", color))
        lower = edge
    bins.append(
        LegendBin(
            f">{lower:,.0f}" if edges else f"{positives[0]:,.0f}–{positives[-1]:,.0f}",
            POPULATION_COLORS[min(len(edges), len(POPULATION_COLORS) - 1)],
        )
    )
    return edges, tuple(bins)


def _population_color_for_value(value: float, edges: list[float]) -> str:
    if not math.isfinite(value) or value <= 0:
        return "#E2E8F0"
    for index, edge in enumerate(edges):
        if value <= edge:
            return POPULATION_COLORS[min(index, len(POPULATION_COLORS) - 1)]
    return POPULATION_COLORS[min(len(edges), len(POPULATION_COLORS) - 1)]


def _read_json_object(path: Path) -> dict[str, object] | None:
    if not path.is_file():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return cast(dict[str, object], payload) if isinstance(payload, dict) else None


def _metadata_matches_current(
    study_area: StudyArea,
    metadata: dict[str, object],
    current_checksums: dict[str, str],
    configuration: AccessibilityConfiguration | None,
) -> tuple[bool, str]:
    """Check persisted accessibility metadata against checksums and configuration.

    Performs zero road-graph parsing and reuses a precomputed checksum dictionary.
    """

    assessment = assess_accessibility_provenance(
        study_area_directory(study_area.study_area_id),
        configuration,
        metadata=metadata,
        current_checksums=current_checksums,
        study_area_id=study_area.study_area_id,
    )
    return assessment.is_current, assessment.reason


def _load_boundary_layer(
    directory: Path,
) -> tuple[
    dict[str, object] | None,
    MapLayerMeta,
    tuple[float, float] | None,
    tuple[tuple[float, float], tuple[float, float]] | None,
]:
    path = directory / "administrative.geojson"
    if not path.is_file():
        return (
            None,
            MapLayerMeta(
                layer_id="boundary",
                label="Study-area boundary",
                status=LayerStatus.UNAVAILABLE,
                default_visible=True,
                note="administrative.geojson is not available for this study area.",
            ),
            None,
            None,
        )
    try:
        frame = gpd.read_file(path)
        if frame.crs is None:
            raise ValueError("Boundary dataset is missing CRS information")
        frame = frame.to_crs("EPSG:4326")
        frame = frame[frame.geometry.notna() & ~frame.geometry.is_empty]
        if frame.empty:
            raise ValueError("Boundary dataset contains no valid geometry")
        union = frame.geometry.union_all()
        centroid = union.centroid
        minx, miny, maxx, maxy = frame.total_bounds
        if not all(math.isfinite(val) for val in (centroid.x, centroid.y, minx, miny, maxx, maxy)):
            raise ValueError("Boundary geometry contains non-finite coordinates")
        features: list[dict[str, object]] = [
            {
                "type": "Feature",
                "geometry": geom.__geo_interface__,
                "properties": {
                    "tooltip": "<strong>Study-area boundary</strong>",
                },
            }
            for geom in frame.geometry
            if geom is not None and not geom.is_empty
        ]
        collection: dict[str, object] = {"type": "FeatureCollection", "features": features}
        center = (float(centroid.y), float(centroid.x))
        bounds = ((float(miny), float(minx)), (float(maxy), float(maxx)))
        meta = MapLayerMeta(
            layer_id="boundary",
            label="Study-area boundary",
            status=LayerStatus.AVAILABLE,
            default_visible=True,
            feature_count=len(features),
            provenance="administrative.geojson (WGS84)",
            note="Administrative polygon outline; single polygon does not support subarea ranking.",
            legend_bins=(LegendBin("Study-area boundary", COLOR_BOUNDARY),),
        )
        return collection, meta, center, bounds
    except (OSError, RuntimeError, ValueError, GEOSException):
        logger.warning("Could not load boundary layer from %s", path, exc_info=True)
        return (
            None,
            MapLayerMeta(
                layer_id="boundary",
                label="Study-area boundary",
                status=LayerStatus.UNAVAILABLE,
                default_visible=True,
                note="Boundary geometry could not be read or has an invalid CRS.",
            ),
            None,
            None,
        )


def _load_facilities_layer(
    directory: Path,
    classification_kind: str,
) -> tuple[
    dict[str, object] | None,
    MapLayerMeta,
    dict[str, int],
    tuple[float, float] | None,
]:
    path = directory / "facilities.geojson"
    if not path.is_file():
        return (
            None,
            MapLayerMeta(
                layer_id="facilities",
                label="Existing mapped facilities",
                status=LayerStatus.UNAVAILABLE,
                default_visible=True,
                note="facilities.geojson is not available; absence does not prove no services.",
            ),
            {},
            None,
        )
    try:
        frame = gpd.read_file(path)
        if frame.crs is None:
            raise ValueError("Facilities dataset is missing CRS information")
        frame = frame.to_crs("EPSG:4326")
        features: list[dict[str, object]] = []
        counts: dict[str, int] = {}
        coords: list[tuple[float, float]] = []
        for _, row in frame.iterrows():
            geom = row.geometry
            if geom is None or geom.is_empty:
                continue
            point = geom if geom.geom_type == "Point" else geom.centroid
            if point.is_empty or not math.isfinite(point.x + point.y):
                continue
            lon, lat = float(point.x), float(point.y)
            if not (-180.0 <= lon <= 180.0 and -90.0 <= lat <= 90.0):
                continue
            raw_type = row.get("facility_type") if "facility_type" in frame.columns else None
            facility_type = (
                str(raw_type).strip()
                if raw_type is not None and str(raw_type).strip() and str(raw_type) != "nan"
                else "unspecified"
            )
            raw_name = row.get("name") if "name" in frame.columns else None
            name = (
                str(raw_name).strip()
                if raw_name is not None and str(raw_name).strip() and str(raw_name) != "nan"
                else "Unnamed mapped facility"
            )
            counts[facility_type] = counts.get(facility_type, 0) + 1
            coords.append((lat, lon))
            color = _facility_color(facility_type)
            prefix = (
                "Synthetic facility" if classification_kind == "synthetic" else "Mapped facility"
            )
            tooltip = (
                f"<strong>{html.escape(prefix)}</strong><br>"
                f"{html.escape(name)}<br>"
                f"Type: {html.escape(facility_type)}"
            )
            features.append(
                {
                    "type": "Feature",
                    "geometry": {"type": "Point", "coordinates": [lon, lat]},
                    "properties": {
                        "category": "mapped_facility",
                        "index": len(features),
                        "name": name,
                        "facility_type": facility_type,
                        "color": color,
                        "tooltip": tooltip,
                    },
                }
            )
        if not features:
            return (
                None,
                MapLayerMeta(
                    layer_id="facilities",
                    label="Existing mapped facilities",
                    status=LayerStatus.UNAVAILABLE,
                    default_visible=True,
                    note=(
                        "No valid facility coordinates found; unmapped areas may still "
                        "have services."
                    ),
                ),
                {},
                None,
            )
        center = (
            sum(lat for lat, _ in coords) / len(coords),
            sum(lon for _, lon in coords) / len(coords),
        )
        legend = tuple(
            LegendBin(f"{ftype.title()} ({count})", _facility_color(ftype))
            for ftype, count in sorted(counts.items())
        )
        label = (
            "Synthetic healthcare facilities"
            if classification_kind == "synthetic"
            else "Existing mapped facilities"
        )
        meta = MapLayerMeta(
            layer_id="facilities",
            label=label,
            status=LayerStatus.AVAILABLE,
            default_visible=True,
            feature_count=len(features),
            provenance="facilities.geojson (WGS84)",
            note=(
                "Mapped locations only; service availability, staffing, and capacity "
                "are not verified. Unmapped areas do not prove absence of healthcare."
            ),
            legend_bins=legend,
        )
        return {"type": "FeatureCollection", "features": features}, meta, counts, center
    except (OSError, RuntimeError, ValueError, GEOSException):
        logger.warning("Could not load facilities layer from %s", path, exc_info=True)
        return (
            None,
            MapLayerMeta(
                layer_id="facilities",
                label="Existing mapped facilities",
                status=LayerStatus.UNAVAILABLE,
                default_visible=True,
                note="Facility geometry could not be read or has an invalid CRS.",
            ),
            {},
            None,
        )


def _load_population_geojson_fallback(
    directory: Path,
    classification_kind: str,
) -> tuple[dict[str, object] | None, MapLayerMeta, float | None, int | None]:
    path = directory / "population.geojson"
    if not path.is_file():
        return (
            None,
            MapLayerMeta(
                layer_id="population",
                label="Modeled population distribution",
                status=LayerStatus.UNAVAILABLE,
                default_visible=False,
                note="No current persisted population cells or population.geojson available.",
            ),
            None,
            None,
        )
    try:
        frame = gpd.read_file(path)
        if frame.crs is None or "population" not in frame.columns:
            raise ValueError("population.geojson is missing CRS or population column")
        frame = frame.to_crs("EPSG:4326")
        valid_rows: list[tuple[Any, float, str, int | None]] = []
        ref_year: int | None = None
        for idx, row in frame.iterrows():
            geom = row.geometry
            if geom is None or geom.is_empty:
                continue
            try:
                pop = float(row["population"])
            except (TypeError, ValueError):
                continue
            if not math.isfinite(pop) or pop < 0:
                continue
            cell_id = str(row.get("cell_id", idx))
            raw_year = row.get("reference_year") if "reference_year" in frame.columns else None
            if raw_year is not None and not (isinstance(raw_year, float) and math.isnan(raw_year)):
                try:
                    ref_year = int(raw_year)
                except (TypeError, ValueError):
                    pass
            valid_rows.append((geom, pop, cell_id, ref_year))
        if not valid_rows:
            raise ValueError("No valid population records found")
        edges, legend_bins = _compute_population_bins([p for _, p, _, _ in valid_rows])
        total = sum(p for _, p, _, _ in valid_rows)
        features: list[dict[str, object]] = []
        is_point = any(geom.geom_type == "Point" for geom, _, _, _ in valid_rows)
        prefix = (
            "Synthetic modeled population"
            if classification_kind == "synthetic"
            else "Modeled population"
        )
        for geom, pop, cell_id, _ in valid_rows:
            color = _population_color_for_value(pop, edges)
            tooltip = (
                f"<strong>{html.escape(prefix)}</strong><br>"
                f"ID: {html.escape(cell_id)}<br>"
                f"Population: {pop:,.1f} (modeled)"
            )
            features.append(
                {
                    "type": "Feature",
                    "geometry": geom.__geo_interface__,
                    "properties": {
                        "population": pop,
                        "color": color,
                        "is_point": is_point,
                        "tooltip": tooltip,
                    },
                }
            )
        label = (
            "Synthetic modeled population"
            if classification_kind == "synthetic"
            else "Modeled population distribution"
        )
        meta = MapLayerMeta(
            layer_id="population",
            label=label,
            status=LayerStatus.AVAILABLE,
            default_visible=False,
            feature_count=len(features),
            provenance="population.geojson (WGS84)",
            analysis_date=str(ref_year) if ref_year is not None else None,
            note="Modeled population estimate from GeoJSON; not an observed census count.",
            legend_bins=legend_bins,
        )
        return {"type": "FeatureCollection", "features": features}, meta, total, ref_year
    except (OSError, RuntimeError, ValueError, GEOSException):
        logger.warning("Could not load population.geojson fallback from %s", path, exc_info=True)
        return (
            None,
            MapLayerMeta(
                layer_id="population",
                label="Modeled population distribution",
                status=LayerStatus.UNAVAILABLE,
                default_visible=False,
                note="population.geojson could not be read or has an invalid schema.",
            ),
            None,
            None,
        )


def _discover_solution_summaries(
    study_area_id: str,
    directory: Path,
    current_checksums: dict[str, str],
    current_analysis_id: str | None,
) -> tuple[tuple[OptimizationSolutionSummary, ...], int]:
    """Inspect persisted MCLP solutions without running the solver or reading road graphs."""

    solutions_root = directory / "optimization" / "solutions"
    if not solutions_root.is_dir():
        return (), 0

    summaries: list[OptimizationSolutionSummary] = []
    incompatible_count = 0
    for child in sorted(solutions_root.iterdir()):
        if not child.is_dir():
            continue
        solution_id = child.name
        if len(solution_id) != 24 or any(ch not in "0123456789abcdef" for ch in solution_id):
            continue
        try:
            solution = load_mclp_solution(study_area_id, solution_id)
        except (FileNotFoundError, OSError, ValueError):
            logger.warning(
                "Persisted optimization solution %s failed integrity checks",
                solution_id,
                exc_info=True,
            )
            incompatible_count += 1
            continue

        manifest = _read_json_object(child / "manifest.json")
        created_at = (
            str(manifest["created_at"])
            if manifest is not None and isinstance(manifest.get("created_at"), str)
            else None
        )

        # Verify that every source file referenced by the solution still matches disk.
        checksums_match = (
            bool(solution.source_dataset_checksums)
            and all(
                current_checksums.get(name) == digest
                for name, digest in solution.source_dataset_checksums.items()
            )
        )
        if not checksums_match:
            incompatible_count += 1
            summaries.append(
                OptimizationSolutionSummary(
                    solution_id=solution.solution_id,
                    baseline_id=solution.baseline_id,
                    candidate_set_id=solution.candidate_set_id,
                    routing_relation_id=solution.routing_relation_id,
                    p=solution.p,
                    selected_site_count=solution.selected_site_count,
                    threshold_seconds=solution.threshold_seconds,
                    newly_covered_population=solution.newly_covered_population,
                    created_at=created_at,
                    compatible=False,
                    is_historical=True,
                    status_note=(
                        "Source datasets changed since this solution was created; "
                        "excluded from the map."
                    ),
                    solution=None,
                )
            )
            continue

        is_historical = (
            current_analysis_id is None or solution.baseline_id != current_analysis_id
        )
        if is_historical:
            note = (
                f"Historical baseline ({solution.baseline_id[:8]}) differs from current "
                f"Accessibility run ({current_analysis_id[:8] if current_analysis_id else 'none'})."
            )
        else:
            note = "Generated from the current Accessibility baseline."
        summaries.append(
            OptimizationSolutionSummary(
                solution_id=solution.solution_id,
                baseline_id=solution.baseline_id,
                candidate_set_id=solution.candidate_set_id,
                routing_relation_id=solution.routing_relation_id,
                p=solution.p,
                selected_site_count=solution.selected_site_count,
                threshold_seconds=solution.threshold_seconds,
                newly_covered_population=solution.newly_covered_population,
                created_at=created_at,
                compatible=True,
                is_historical=is_historical,
                status_note=note,
                solution=solution,
            )
        )

    # Prefer current-baseline solutions first, then newest/largest id deterministically.
    summaries.sort(
        key=lambda item: (
            not item.compatible,
            item.is_historical,
            item.created_at or "",
            item.solution_id,
        )
    )
    return tuple(summaries), incompatible_count


def _build_optimization_layer(
    solutions: tuple[OptimizationSolutionSummary, ...],
    selected_solution_id: str | None,
) -> tuple[dict[str, object] | None, MapLayerMeta, str | None]:
    compatible = [item for item in solutions if item.compatible and item.solution is not None]
    if not compatible:
        if solutions:
            return (
                None,
                MapLayerMeta(
                    layer_id="optimization",
                    label="Resource Planning locations",
                    status=LayerStatus.INCOMPATIBLE,
                    default_visible=False,
                    is_hypothetical=True,
                    note=(
                        "Persisted optimization solutions do not match current source "
                        "dataset checksums and are not displayed."
                    ),
                ),
                None,
            )
        return (
            None,
            MapLayerMeta(
                layer_id="optimization",
                label="Resource Planning locations",
                status=LayerStatus.UNAVAILABLE,
                default_visible=False,
                is_hypothetical=True,
                note="No persisted Resource Planning solutions exist for this study area.",
            ),
            None,
        )

    chosen = next(
        (item for item in compatible if item.solution_id == selected_solution_id),
        compatible[0],
    )
    assert chosen.solution is not None
    sol = chosen.solution
    site_tuples = tuple(
        (site.candidate_id, site.longitude, site.latitude) for site in sol.selected_sites
    )
    collection = selected_site_feature_collection(site_tuples)
    baseline_note = (
        f"Historical baseline {sol.baseline_id[:8]}"
        if chosen.is_historical
        else f"Current baseline {sol.baseline_id[:8]}"
    )
    features = cast(list[dict[str, object]], collection["features"])
    for feature in features:
        props = cast(dict[str, object], feature["properties"])
        candidate_id = str(props.get("candidate_id", ""))
        props["solution_id"] = sol.solution_id
        props["baseline_id"] = sol.baseline_id
        props["is_historical"] = chosen.is_historical
        props["color"] = COLOR_CANDIDATE_SITE
        props["tooltip"] = (
            "<strong>Hypothetical planning candidate</strong><br>"
            f"ID: {html.escape(candidate_id[:12])}<br>"
            f"Solution: {html.escape(sol.solution_id[:8])} "
            f"(p={sol.p}, {sol.threshold_seconds / 60.0:g} min)<br>"
            f"{html.escape(baseline_note)}<br>"
            "Not an existing or operationally verified clinic."
        )

    label = (
        "Hypothetical planning sites (historical)"
        if chosen.is_historical
        else "Hypothetical planning sites"
    )
    meta = MapLayerMeta(
        layer_id="optimization",
        label=label,
        status=LayerStatus.AVAILABLE,
        default_visible=False,
        feature_count=len(features),
        provenance=(
            f"optimization/solutions/{sol.solution_id[:8]} "
            f"(baseline {sol.baseline_id[:8]})"
        ),
        analysis_date=chosen.created_at,
        note=(
            f"{chosen.status_note} Candidate sites are hypothetical road-associated "
            "locations, not existing clinics; land access, permissions, safety, and "
            "staffing are unverified."
        ),
        is_historical=chosen.is_historical,
        is_hypothetical=True,
        legend_bins=(
            LegendBin(
                "Hypothetical site (historical)"
                if chosen.is_historical
                else "Hypothetical selected site",
                COLOR_CANDIDATE_SITE,
            ),
        ),
    )
    return collection, meta, sol.solution_id


def _load_cell_derived_layers(
    study_area: StudyArea,
    directory: Path,
    current_checksums: dict[str, str],
    classification_kind: str,
    selected_threshold_minutes: int | None,
) -> dict[str, Any]:
    """Load fresh accessibility-cells.parquet once for population, accessibility, and priority."""

    result: dict[str, Any] = {
        "population_geojson": None,
        "population_meta": None,
        "population_total": None,
        "population_year": study_area.population_reference_year,
        "population_source_label": "",
        "accessibility_geojson": None,
        "accessibility_meta": MapLayerMeta(
            layer_id="accessibility",
            label="Modeled travel-time accessibility",
            status=LayerStatus.UNAVAILABLE,
            default_visible=False,
            note="No persisted accessibility analysis found for this study area.",
        ),
        "accessibility_status": LayerStatus.UNAVAILABLE,
        "accessibility_analysis_id": None,
        "accessibility_created_at": None,
        "accessibility_algorithm_version": None,
        "accessibility_facility_types": (),
        "accessibility_dataset_fingerprint": None,
        "accessibility_configuration_fingerprint": None,
        "accessibility_result_fingerprint": None,
        "accessibility_travel_mode": None,
        "accessibility_connector_speed_mps": None,
        "accessibility_evidence": None,
        "accessibility_fingerprint_schema": "unavailable",
        "accessibility_result_fingerprint_status": "unavailable",
        "accessibility_currentness_reason": "",
        "accessibility_note": "No persisted accessibility analysis found.",
        "thresholds": (),
        "selected_threshold": None,
        "priority_geojson": None,
        "priority_meta": MapLayerMeta(
            layer_id="priority",
            label="Priority Areas screening",
            status=LayerStatus.UNAVAILABLE,
            default_visible=False,
            note="Requires current persisted accessibility cell outputs.",
        ),
        "priority_status": LayerStatus.UNAVAILABLE,
        "priority_coverage_percent": None,
        "priority_score_percent": None,
        "priority_components": {},
        "priority_note": "Requires current persisted accessibility cell outputs.",
    }

    metadata_path = directory / "accessibility-analysis.json"
    cells_path = directory / "accessibility-cells.parquet"
    metadata = _read_json_object(metadata_path)
    if metadata is None or not cells_path.is_file():
        return result

    try:
        configuration: AccessibilityConfiguration | None = resolve_accessibility_configuration(
            study_area
        )
    except ValueError:
        configuration = None

    road_graph_checksum = current_checksums.get("roads.graphml")
    road_graph_declaration = (
        authoritative_road_graph_crs(
            study_area.study_area_id,
            road_graph_checksum,
        )
        if road_graph_checksum is not None
        else None
    )
    assessment: AccessibilityProvenanceAssessment = assess_accessibility_provenance(
        directory,
        configuration,
        metadata=metadata,
        current_checksums=current_checksums,
        study_area_id=study_area.study_area_id,
        road_graph_declaration=road_graph_declaration,
    )
    is_current = assessment.is_current
    freshness_reason = assessment.reason
    analysis_id = (
        str(metadata["analysis_id"])
        if isinstance(metadata.get("analysis_id"), str)
        else None
    )
    created_at = (
        str(metadata["created_at"])
        if isinstance(metadata.get("created_at"), str)
        else None
    )
    algorithm_version = (
        str(metadata["algorithm_version"])
        if isinstance(metadata.get("algorithm_version"), str)
        else None
    )
    parameters = cast(dict[str, object], metadata.get("parameters") or {})
    result["accessibility_fingerprint_schema"] = assessment.fingerprint_schema
    result["accessibility_result_fingerprint_status"] = (
        assessment.result_fingerprint_status
    )
    result["accessibility_currentness_reason"] = assessment.reason
    dataset_fingerprint = (
        str(metadata["dataset_fingerprint"])
        if isinstance(metadata.get("dataset_fingerprint"), str)
        else None
    )
    result["accessibility_configuration_fingerprint"] = (
        str(parameters["configuration_fingerprint"])
        if isinstance(parameters.get("configuration_fingerprint"), str)
        else (
            str(metadata["configuration_fingerprint"])
            if isinstance(metadata.get("configuration_fingerprint"), str)
            else None
        )
    )
    result["accessibility_result_fingerprint"] = (
        str(parameters["result_fingerprint"])
        if isinstance(parameters.get("result_fingerprint"), str)
        else None
    )
    result["accessibility_travel_mode"] = (
        str(parameters["travel_mode"])
        if isinstance(parameters.get("travel_mode"), str)
        else None
    )
    raw_connector_speed = parameters.get("connector_speed_mps")
    result["accessibility_connector_speed_mps"] = (
        float(raw_connector_speed)
        if isinstance(raw_connector_speed, (int, float))
        and not isinstance(raw_connector_speed, bool)
        else None
    )
    result["accessibility_dataset_fingerprint"] = dataset_fingerprint
    configuration_fingerprint = result["accessibility_configuration_fingerprint"]
    result_fingerprint = result["accessibility_result_fingerprint"]
    travel_mode = result["accessibility_travel_mode"]
    connector_speed_mps = result["accessibility_connector_speed_mps"]

    if not is_current:
        stale_note = f"Stale: {freshness_reason}"
        result["accessibility_status"] = LayerStatus.STALE
        result["accessibility_analysis_id"] = analysis_id
        result["accessibility_created_at"] = created_at
        result["accessibility_algorithm_version"] = algorithm_version
        result["accessibility_dataset_fingerprint"] = dataset_fingerprint
        result["accessibility_configuration_fingerprint"] = configuration_fingerprint
        result["accessibility_result_fingerprint"] = result_fingerprint
        result["accessibility_travel_mode"] = travel_mode
        result["accessibility_connector_speed_mps"] = connector_speed_mps
        result["accessibility_note"] = stale_note
        result["accessibility_meta"] = MapLayerMeta(
            layer_id="accessibility",
            label="Modeled travel-time accessibility",
            status=LayerStatus.STALE,
            default_visible=False,
            provenance="accessibility-analysis.json (out of date)",
            analysis_date=created_at,
            note=stale_note,
        )
        result["priority_status"] = LayerStatus.STALE
        result["priority_note"] = stale_note
        result["priority_meta"] = MapLayerMeta(
            layer_id="priority",
            label="Priority Areas screening",
            status=LayerStatus.STALE,
            default_visible=False,
            provenance="accessibility-cells.parquet (out of date)",
            analysis_date=created_at,
            note=stale_note,
        )
        result["population_meta"] = MapLayerMeta(
            layer_id="population",
            label="Modeled population distribution",
            status=LayerStatus.STALE,
            default_visible=False,
            provenance="accessibility-cells.parquet (out of date)",
            analysis_date=created_at,
            note=stale_note,
        )
        return result

    parameters = cast(dict[str, object], metadata.get("parameters") or {})
    raw_thresholds = parameters.get("threshold_minutes")
    thresholds = tuple(
        int(val)
        for val in raw_thresholds
        if isinstance(raw_thresholds, list) and type(val) is int and val > 0
    ) if isinstance(raw_thresholds, list) else ()
    if not thresholds and configuration is not None:
        thresholds = configuration.thresholds_minutes
    effective_facilities_raw = parameters.get("effective_facility_categories")
    if not isinstance(effective_facilities_raw, list):
        effective_facilities_raw = parameters.get("facility_types")
    facility_types = (
        tuple(str(item) for item in effective_facilities_raw if isinstance(item, str))
        if isinstance(effective_facilities_raw, list)
        else ()
    )

    chosen_threshold: int | None = None
    if thresholds:
        if selected_threshold_minutes in thresholds:
            chosen_threshold = selected_threshold_minutes
        elif 30 in thresholds:
            chosen_threshold = 30
        else:
            chosen_threshold = thresholds[0]

    summary = _read_json_object(directory / "accessibility-summary.json")
    evidence = load_accessibility_evidence(
        study_area.study_area_id,
        metadata=metadata,
        summary=summary,
        configuration=configuration,
        current_checksums=current_checksums,
        assessment=assessment,
    )
    if evidence is not None:
        result["accessibility_evidence"] = evidence
        result["accessibility_dataset_fingerprint"] = evidence.dataset_fingerprint
        result["accessibility_configuration_fingerprint"] = (
            evidence.configuration_fingerprint
        )
        result["accessibility_result_fingerprint"] = evidence.result_fingerprint
        result["accessibility_travel_mode"] = evidence.travel_mode
        result["accessibility_connector_speed_mps"] = evidence.connector_speed_mps
        facility_types = evidence.facility_categories

    try:
        frame = gpd.read_parquet(cells_path)
        missing_cols = _REQUIRED_CELL_COLUMNS - set(frame.columns)
        if missing_cols:
            raise ValueError(
                f"Persisted cells missing required columns: {', '.join(sorted(missing_cols))}"
            )
        if frame.crs is None:
            raise ValueError("Persisted accessibility cells have no CRS")
        frame = frame.to_crs("EPSG:4326")
        if frame.empty:
            raise ValueError("Persisted accessibility cells are empty")
        if set(frame["study_area_id"].dropna().astype(str).unique()) != {
            study_area.study_area_id
        }:
            raise ValueError("Persisted cells do not match selected study area")
        if analysis_id is not None and set(
            frame["analysis_id"].dropna().astype(str).unique()
        ) != {analysis_id}:
            raise ValueError("Persisted cells do not match metadata analysis_id")
    except (OSError, RuntimeError, ValueError, GEOSException):
        logger.warning("Could not read persisted accessibility cells %s", cells_path, exc_info=True)
        bad_note = "Persisted accessibility-cells.parquet is unreadable or invalid."
        result["accessibility_status"] = LayerStatus.UNAVAILABLE
        result["accessibility_note"] = bad_note
        result["accessibility_meta"] = MapLayerMeta(
            layer_id="accessibility",
            label="Modeled travel-time accessibility",
            status=LayerStatus.UNAVAILABLE,
            default_visible=False,
            note=bad_note,
        )
        return result

    # Build population, accessibility, and priority GeoJSON in one pass over cells.
    valid_populations: list[float] = []
    equity_inputs: list[EquityCellInput] = []
    pop_features: list[dict[str, object]] = []
    acc_features: list[dict[str, object]] = []
    pri_features: list[dict[str, object]] = []
    ref_year: int | None = study_area.population_reference_year
    if "reference_year" in frame.columns:
        non_null_years = frame["reference_year"].dropna()
        if not non_null_years.empty:
            try:
                ref_year = int(non_null_years.iloc[0])
            except (TypeError, ValueError):
                pass

    row_records: list[tuple[str, Any, float, str, float | None]] = []
    for row in frame.itertuples():
        geom = row.geometry
        if geom is None or geom.is_empty:
            continue
        pop = float(row.population)
        if not math.isfinite(pop) or pop < 0:
            continue
        cell_id = str(row.cell_id)
        status = str(row.reachability_status)
        raw_time = row.total_travel_time_s
        travel_time_s: float | None = None
        if raw_time is not None:
            candidate_t = float(raw_time)
            if math.isfinite(candidate_t) and candidate_t >= 0:
                travel_time_s = candidate_t
        valid_populations.append(pop)
        row_records.append((cell_id, geom, pop, status, travel_time_s))
        equity_inputs.append(
            EquityCellInput(
                cell_id=cell_id,
                population=pop,
                reachability_status=status,
                travel_time_s=travel_time_s,
            )
        )

    if not row_records:
        return result

    edges, pop_legend_bins = _compute_population_bins(valid_populations)
    total_population = sum(valid_populations)
    modeled_prefix = (
        "Synthetic modeled population"
        if classification_kind == "synthetic"
        else "Modeled population"
    )
    active_bands: set[str] = set()
    active_priority: set[str] = set()

    for cell_id, geom, pop, status, travel_time_s in row_records:
        geom_json = geom.__geo_interface__
        pop_color = _population_color_for_value(pop, edges)
        pop_features.append(
            {
                "type": "Feature",
                "geometry": geom_json,
                "properties": {
                    "population": pop,
                    "color": pop_color,
                    "tooltip": (
                        f"<strong>{html.escape(modeled_prefix)}</strong><br>"
                        f"Cell: {html.escape(cell_id)}<br>"
                        f"Population: {pop:,.1f} (modeled)"
                    ),
                },
            }
        )

        band = _travel_time_band(status, travel_time_s)
        active_bands.add(band)
        band_color = TRAVEL_TIME_COLORS[band]
        if travel_time_s is not None and status == "reachable":
            time_label = f"{travel_time_s / 60.0:.1f} min"
        else:
            time_label = f"Unavailable ({status})"
        acc_features.append(
            {
                "type": "Feature",
                "geometry": geom_json,
                "properties": {
                    "band": band,
                    "color": band_color,
                    "tooltip": (
                        "<strong>Modeled accessibility</strong><br>"
                        f"Cell: {html.escape(cell_id)}<br>"
                        f"Modeled travel time: {html.escape(time_label)}<br>"
                        f"Population: {pop:,.1f} (modeled)"
                    ),
                },
            }
        )

        if chosen_threshold is not None:
            if status == "reachable" and travel_time_s is not None:
                component = (
                    PopulationComponent.REACHABLE_WITHIN_THRESHOLD.value
                    if travel_time_s <= chosen_threshold * 60.0
                    else PopulationComponent.REACHABLE_BEYOND_THRESHOLD.value
                )
            elif status == "unreachable":
                component = PopulationComponent.NETWORK_UNREACHABLE.value
            else:
                component = PopulationComponent.UNSNAPPED.value
            active_priority.add(component)
            pri_color = PRIORITY_COLORS[component]
            comp_label = next(
                (label for key, label, _ in PRIORITY_COMPONENT_META if key == component),
                component,
            )
            pri_features.append(
                {
                    "type": "Feature",
                    "geometry": geom_json,
                    "properties": {
                        "component": component,
                        "color": pri_color,
                        "tooltip": (
                            f"<strong>Priority screen ({chosen_threshold} min)</strong><br>"
                            f"Cell: {html.escape(cell_id)}<br>"
                            f"Status: {html.escape(comp_label)}<br>"
                            f"Population: {pop:,.1f} (modeled)"
                        ),
                    },
                }
            )

    pop_label = (
        "Synthetic modeled population"
        if classification_kind == "synthetic"
        else "Modeled population distribution"
    )
    result["population_geojson"] = {"type": "FeatureCollection", "features": pop_features}
    result["population_total"] = total_population
    result["population_year"] = ref_year
    result["population_source_label"] = "Persisted population cells (modeled estimate)"
    result["population_meta"] = MapLayerMeta(
        layer_id="population",
        label=pop_label,
        status=LayerStatus.AVAILABLE,
        default_visible=False,
        feature_count=len(pop_features),
        provenance=f"accessibility-cells.parquet (ref. year {ref_year or 'unknown'})",
        analysis_date=created_at,
        note=(
            "Modeled population estimates retained without fractional area weighting; "
            "not an observed census count. Nodata pixels are excluded, not treated as zero."
        ),
        legend_bins=pop_legend_bins,
    )

    acc_legend = tuple(
        LegendBin(label, color)
        for key, label, color in TRAVEL_TIME_BANDS
        if key in active_bands
    )
    scope_text = ", ".join(facility_types) if facility_types else "all mapped categories"
    result["accessibility_geojson"] = {"type": "FeatureCollection", "features": acc_features}
    result["accessibility_status"] = LayerStatus.AVAILABLE
    result["accessibility_analysis_id"] = analysis_id
    result["accessibility_created_at"] = created_at
    result["accessibility_algorithm_version"] = algorithm_version
    result["accessibility_facility_types"] = facility_types
    result["accessibility_note"] = (
        f"Modeled driving access to {scope_text}; not proof of real-world service availability."
    )
    result["thresholds"] = thresholds
    result["selected_threshold"] = chosen_threshold
    result["accessibility_meta"] = MapLayerMeta(
        layer_id="accessibility",
        label="Modeled travel-time accessibility",
        status=LayerStatus.AVAILABLE,
        default_visible=True,
        feature_count=len(acc_features),
        provenance=(
            f"accessibility-analysis.json ({analysis_id[:8] if analysis_id else 'n/a'}) · "
            f"{scope_text}"
        ),
        analysis_date=created_at,
        note=result["accessibility_note"],
        legend_bins=acc_legend,
    )

    if chosen_threshold is not None:
        screening = summarize_threshold(equity_inputs, chosen_threshold)
        if screening.status == EquityStatus.READY:
            result["priority_status"] = LayerStatus.AVAILABLE
            result["priority_coverage_percent"] = screening.coverage_percent
            result["priority_score_percent"] = screening.priority_score
            result["priority_components"] = {
                key.value: val.population for key, val in screening.components.items()
            }
            result["priority_note"] = (
                f"Population not demonstrated within {chosen_threshold} min modeled threshold; "
                "not a weighted equity index, clinical risk score, or proof of deprivation."
            )
            result["priority_geojson"] = {"type": "FeatureCollection", "features": pri_features}
            result["priority_meta"] = MapLayerMeta(
                layer_id="priority",
                label=f"Priority Areas screen ({chosen_threshold} min)",
                status=LayerStatus.AVAILABLE,
                default_visible=False,
                feature_count=len(pri_features),
                provenance=(
                    f"summarize_threshold · analysis {analysis_id[:8] if analysis_id else 'n/a'}"
                ),
                analysis_date=created_at,
                note=result["priority_note"],
                legend_bins=tuple(
                    LegendBin(label, color)
                    for key, label, color in PRIORITY_COMPONENT_META
                    if key in active_priority
                ),
            )
        else:
            result["priority_status"] = LayerStatus.UNAVAILABLE
            result["priority_note"] = "Insufficient eligible population for priority screening."
    return result


def load_health_map_bundle(
    study_area_id: str,
    selected_threshold_minutes: int | None = None,
    selected_solution_id: str | None = None,
) -> HealthMapBundle:
    """Assemble all available, validated, persisted layers for one study area."""

    study_area = next(
        (area for area in list_study_areas() if area.study_area_id == study_area_id),
        None,
    )
    if study_area is None:
        raise ValueError(f"Unknown study area: {study_area_id}")

    records = tuple(list_catalog(study_area_id))
    cls_label = study_area_classification_label(study_area_id, records)
    cls_kind = _classification_kind(study_area_id, records)
    directory = study_area_directory(study_area_id)

    # Compute source checksums once (streams bytes only; never loads roads.graphml into NetworkX).
    current_checksums = source_checksums(directory) if directory.is_dir() else {}

    boundary_geojson, boundary_meta, boundary_center, bounds = _load_boundary_layer(directory)
    facilities_geojson, facilities_meta, facility_counts, facilities_center = (
        _load_facilities_layer(directory, cls_kind)
    )
    cell_data = _load_cell_derived_layers(
        study_area,
        directory,
        current_checksums,
        cls_kind,
        selected_threshold_minutes,
    )

    population_geojson = cell_data["population_geojson"]
    population_meta = cell_data["population_meta"]
    population_total = cell_data["population_total"]
    population_year = cell_data["population_year"]
    population_source_label = cell_data["population_source_label"]

    if population_geojson is None:
        # When cell outputs are unavailable or stale, check validated population.geojson.
        fb_geojson, fb_meta, fb_total, fb_year = _load_population_geojson_fallback(
            directory,
            cls_kind,
        )
        if fb_geojson is not None:
            population_geojson = fb_geojson
            population_meta = fb_meta
            population_total = fb_total
            population_year = fb_year
            population_source_label = "Persisted population.geojson (modeled estimate)"
        elif population_meta is None:
            population_meta = fb_meta

    solutions, incompatible_count = _discover_solution_summaries(
        study_area_id,
        directory,
        current_checksums,
        cell_data["accessibility_analysis_id"],
    )
    opt_geojson, opt_meta, active_solution_id = _build_optimization_layer(
        solutions,
        selected_solution_id,
    )

    center = boundary_center or facilities_center
    if center is None and opt_geojson is not None:
        opt_features = cast(list[dict[str, object]], opt_geojson.get("features", []))
        coords = [
            cast(list[float], cast(dict[str, object], feat["geometry"])["coordinates"])
            for feat in opt_features
            if isinstance(feat.get("geometry"), dict)
        ]
        if coords:
            center = (
                sum(float(c[1]) for c in coords) / len(coords),
                sum(float(c[0]) for c in coords) / len(coords),
            )

    layers: dict[str, MapLayerMeta] = {
        "boundary": boundary_meta,
        "population": population_meta,
        "facilities": facilities_meta,
        "accessibility": cell_data["accessibility_meta"],
        "priority": cell_data["priority_meta"],
        "optimization": opt_meta,
    }
    geojson: dict[str, dict[str, object]] = {}
    if boundary_geojson is not None:
        geojson["boundary"] = boundary_geojson
    if population_geojson is not None:
        geojson["population"] = population_geojson
    if facilities_geojson is not None:
        geojson["facilities"] = facilities_geojson
    if cell_data["accessibility_geojson"] is not None:
        geojson["accessibility"] = cell_data["accessibility_geojson"]
    if cell_data["priority_geojson"] is not None:
        geojson["priority"] = cell_data["priority_geojson"]
    if opt_geojson is not None:
        geojson["optimization"] = opt_geojson

    limitations: list[str] = [
        "All population values shown are modeled estimates, not observed census counts.",
        (
            "Mapped healthcare facilities reflect community/source records only; "
            "unmapped areas do not prove absence of healthcare services, and operational "
            "capacity or clinical suitability are unverified."
        ),
        (
            "Accessibility travel times are modeled estimates based on road-category speed "
            "assumptions and connector distances, not observed traffic."
        ),
        (
            "Priority Areas screening reports population not demonstrated within the selected "
            "modeled threshold; it is not a clinical risk or deprivation index."
        ),
        (
            "Resource Planning locations are hypothetical planning candidates, not existing "
            "or approved clinics."
        ),
    ]
    if cls_kind == "synthetic":
        limitations.insert(
            0,
            "SYNTHETIC DEMONSTRATION DATA: Fictional geometry and values for testing only. "
            "Do not use for real healthcare planning.",
        )
    elif cls_kind == "mixed":
        limitations.insert(
            0,
            "MIXED CLASSIFICATION: This study area contains both real and synthetic catalog "
            "records. Verify dataset provenance before interpreting results.",
        )

    area_title = study_area.administrative_region or study_area.country_name
    acc_id = cell_data["accessibility_analysis_id"]
    acc_ver = cell_data["accessibility_algorithm_version"]
    evidence = cell_data["accessibility_evidence"]
    if evidence is not None:
        selected_row = evidence.row_for(cell_data["selected_threshold"])
        provenance_items = [
            ("Study area", f"{evidence.study_area_name} ({study_area.iso_country_code})"),
            ("Classification", cls_label),
            ("Study-area status", study_area.data_availability.value.replace("_", " ")),
            ("Projected CRS", study_area.projected_crs or "Not configured"),
            ("Population dataset", evidence.population_dataset_label),
            (
                "Modeled population denominator",
                (
                    f"{evidence.total_valid_population:,.2f} modeled people"
                    if evidence.total_valid_population is not None
                    else "Unavailable"
                ),
            ),
            ("Accessibility analysis", f"{evidence.analysis_id} ({evidence.algorithm_version})"),
            ("Analysis timestamp", evidence.created_at or "Unavailable"),
            (
                "Facility categories",
                ", ".join(evidence.facility_categories) or "Unavailable",
            ),
            (
                "Included mapped facilities",
                (
                    f"{evidence.included_facility_count:,}"
                    if evidence.included_facility_count is not None
                    else "Unavailable"
                ),
            ),
            (
                "Travel mode",
                evidence.travel_mode.title() if evidence.travel_mode else "Unavailable",
            ),
            (
                "Accessibility threshold",
                (
                    f"{selected_row.threshold_minutes} minutes"
                    if selected_row is not None
                    else "Unavailable"
                ),
            ),
            (
                "Modeled coverage",
                (
                    f"{selected_row.coverage_percent:.2f}%"
                    if selected_row is not None
                    and selected_row.coverage_percent is not None
                    else "Unavailable"
                ),
            ),
            (
                "Population within modeled threshold",
                (
                    f"{selected_row.covered_population:,.2f} modeled people"
                    if selected_row is not None
                    and selected_row.covered_population is not None
                    else "Unavailable"
                ),
            ),
            (
                (
                    "Population outside the modeled "
                    f"{selected_row.threshold_minutes}-minute accessibility threshold"
                    if selected_row is not None
                    else "Population outside the modeled accessibility threshold"
                ),
                (
                    f"{selected_row.population_outside_threshold:,.2f} modeled people "
                    "(complement; not confirmed medical deprivation)"
                    if selected_row is not None
                    and selected_row.population_outside_threshold is not None
                    else "Unavailable"
                ),
            ),
            (
                "Connector speed",
                (
                    f"{evidence.connector_speed_mps:g} m/s"
                    if evidence.connector_speed_mps is not None
                    else "Unavailable"
                ),
            ),
            ("Dataset fingerprint", evidence.dataset_fingerprint or "Unavailable"),
            (
                "Legacy configuration fingerprint (v1)",
                evidence.configuration_fingerprint or "Unavailable",
            ),
            (
                "Result-affecting fingerprint (v2)",
                evidence.result_fingerprint
                or (
                    "Unavailable — this artifact predates result-fingerprint v2; "
                    "the legacy configuration fingerprint is not reinterpreted as v2."
                ),
            ),
            (
                "Fingerprint verification",
                (
                    "Result-fingerprint v2 verified"
                    if evidence.result_fingerprint_status == "verified"
                    else "Legacy configuration fingerprint verified; run-specific "
                    "result-fingerprint v2 unavailable"
                ),
            ),
        ]
    else:
        provenance_items = [
            ("Study area", f"{area_title} ({study_area.iso_country_code})"),
            ("Classification", cls_label),
            ("Study-area status", study_area.data_availability.value.replace("_", " ")),
            ("Projected CRS", study_area.projected_crs or "Not configured"),
            ("Population source", population_source_label or "Unavailable"),
            (
                "Accessibility analysis",
                f"{acc_id} ({acc_ver})" if acc_id else "Unavailable",
            ),
            (
                "Accessibility date",
                cell_data["accessibility_created_at"] or "Unavailable",
            ),
            (
                "Facility categories",
                (
                    ", ".join(cell_data["accessibility_facility_types"])
                    if cell_data["accessibility_facility_types"]
                    else "Unavailable"
                ),
            ),
            ("Travel mode", cell_data["accessibility_travel_mode"] or "Unavailable"),
            (
                "Connector speed",
                (
                    f"{cell_data['accessibility_connector_speed_mps']:g} m/s"
                    if cell_data["accessibility_connector_speed_mps"] is not None
                    else "Unavailable"
                ),
            ),
            (
                "Dataset fingerprint",
                cell_data["accessibility_dataset_fingerprint"] or "Unavailable",
            ),
            (
                "Legacy configuration fingerprint (v1)",
                cell_data["accessibility_configuration_fingerprint"] or "Unavailable",
            ),
            (
                "Result-affecting fingerprint (v2)",
                cell_data["accessibility_result_fingerprint"] or "Unavailable",
            ),
        ]
    if active_solution_id is not None:
        chosen = next(
            (item for item in solutions if item.solution_id == active_solution_id),
            None,
        )
        if chosen is not None:
            provenance_items.append(
                (
                    "Selected solution",
                    f"{chosen.solution_id[:8]} · baseline {chosen.baseline_id[:8]}"
                    + (" (historical)" if chosen.is_historical else ""),
                )
            )

    return HealthMapBundle(
        study_area=study_area,
        classification_label=cls_label,
        classification_kind=cls_kind,
        center=center,
        bounds=bounds,
        layers=layers,
        geojson=geojson,
        thresholds_minutes=cell_data["thresholds"],
        selected_threshold_minutes=cell_data["selected_threshold"],
        accessibility_status=cell_data["accessibility_status"],
        accessibility_analysis_id=cell_data["accessibility_analysis_id"],
        accessibility_created_at=cell_data["accessibility_created_at"],
        accessibility_algorithm_version=cell_data["accessibility_algorithm_version"],
        accessibility_facility_types=cell_data["accessibility_facility_types"],
        accessibility_dataset_fingerprint=cell_data["accessibility_dataset_fingerprint"],
        accessibility_configuration_fingerprint=cell_data[
            "accessibility_configuration_fingerprint"
        ],
        accessibility_result_fingerprint=cell_data["accessibility_result_fingerprint"],
        accessibility_travel_mode=cell_data["accessibility_travel_mode"],
        accessibility_connector_speed_mps=cell_data[
            "accessibility_connector_speed_mps"
        ],
        accessibility_note=cell_data["accessibility_note"],
        modeled_population_total=population_total,
        population_reference_year=population_year,
        population_source_label=population_source_label,
        facility_type_counts=facility_counts,
        priority_status=cell_data["priority_status"],
        priority_coverage_percent=cell_data["priority_coverage_percent"],
        priority_score_percent=cell_data["priority_score_percent"],
        priority_component_populations=cell_data["priority_components"],
        priority_note=cell_data["priority_note"],
        optimization_solutions=solutions,
        incompatible_solution_count=incompatible_count,
        selected_solution_id=active_solution_id,
        limitations=tuple(limitations),
        provenance_items=tuple(provenance_items),
        accessibility_evidence=evidence,
    )


def map_layer_js_payload(bundle: HealthMapBundle) -> str:
    """Serialize all displayable GeoJSON layers safely for client-side Leaflet toggling."""

    payload: dict[str, object] = {}
    for layer_id in LAYER_IDS:
        meta = bundle.layers[layer_id]
        if meta.can_display and layer_id in bundle.geojson:
            payload[layer_id] = {
                "data": bundle.geojson[layer_id],
                "visible": meta.default_visible,
            }
    return json_for_map(payload)


def file_sha256_prefix(path: Path) -> str:
    """Compute a short SHA-256 hex digest for lightweight provenance display."""

    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()[:12]
