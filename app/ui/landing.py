# ruff: noqa: E501
"""Premium public landing experience for HealthReach AI.

All quantitative and geographic details in the interactive preview come from
the existing validated Azilal pilot artifacts. The preview reads only the small
persisted geometry, summary, and health snapshots; it never opens the road
graph. When validated data is unavailable it renders an honest configuration
state instead of sample numbers.
"""

from __future__ import annotations

import json
import logging
import math
from dataclasses import dataclass
from functools import lru_cache
from html import escape
from typing import Any

from nicegui import ui

from app.data_engineering.catalog import list_study_areas
from app.data_engineering.storage import study_area_directory
from app.geospatial.evidence import load_accessibility_evidence
from app.health_burden.service import get_health_burden_context
from app.ui.components import render_public_footer, render_public_header

logger = logging.getLogger(__name__)

_PILOT_STUDY_AREA_ID = "morocco-azilal"
_MAP_WIDTH = 640.0
_MAP_HEIGHT = 440.0


@dataclass(frozen=True)
class MapPoint:
    x: float
    y: float
    color: str
    name: str
    facility_type: str


@dataclass(frozen=True)
class LandingIntelligence:
    region: str
    country: str
    boundary_path: str
    points: tuple[MapPoint, ...]
    population: float | None
    population_year: int | None
    coverage: float | None
    priority_screen: float | None
    threshold_minutes: int | None
    facility_count: int
    layer_status: tuple[tuple[str, str], ...]
    covered_population: float | None
    outside_population: float | None
    unreachable_population: float | None
    unsnapped_population: float | None
    observations: tuple[tuple[str, str, str], ...]
    region_context_count: int
    country_context_count: int
    facility_categories: tuple[str, ...] = ()
    population_dataset: str = "Unavailable"
    analysis_id: str | None = None
    analysis_timestamp: str | None = None
    reachable_beyond_population: float | None = None


def _rings(geometry: dict[str, Any]) -> list[list[list[float]]]:
    geom_type = geometry.get("type")
    coordinates = geometry.get("coordinates")
    if geom_type == "Polygon" and isinstance(coordinates, (list, tuple)) and coordinates:
        return [coordinates[0]]
    if geom_type == "MultiPolygon" and isinstance(coordinates, (list, tuple)):
        return [polygon[0] for polygon in coordinates if isinstance(polygon, list) and polygon]
    return []


def _project(lon: float, lat: float, bounds: tuple[float, float, float, float]) -> tuple[float, float]:
    min_lon, min_lat, max_lon, max_lat = bounds
    mid_lat = math.radians((min_lat + max_lat) / 2.0)
    lon_span = max((max_lon - min_lon) * math.cos(mid_lat), 1e-9)
    lat_span = max(max_lat - min_lat, 1e-9)
    pad_x, pad_y = 54.0, 38.0
    scale = min((_MAP_WIDTH - 2 * pad_x) / lon_span, (_MAP_HEIGHT - 2 * pad_y) / lat_span)
    drawn_width = lon_span * scale
    drawn_height = lat_span * scale
    offset_x = (_MAP_WIDTH - drawn_width) / 2.0
    offset_y = (_MAP_HEIGHT - drawn_height) / 2.0
    x = offset_x + (lon - min_lon) * math.cos(mid_lat) * scale
    y = _MAP_HEIGHT - offset_y - (lat - min_lat) * scale
    return round(x, 1), round(y, 1)


def _human_label(value: str) -> str:
    return value.replace("_", " ").strip().capitalize()


def _optional_float(value: object) -> float | None:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        number = float(value)
        if math.isfinite(number):
            return number
    return None


@lru_cache(maxsize=1)
def load_landing_intelligence() -> LandingIntelligence | None:
    """Load real pilot values from small persisted artifacts without the road graph."""
    try:
        pilot = next(
            (area for area in list_study_areas() if area.study_area_id == _PILOT_STUDY_AREA_ID),
            None,
        )
        if pilot is None:
            return None
        directory = study_area_directory(_PILOT_STUDY_AREA_ID)
        boundary_doc = json.loads((directory / "administrative.geojson").read_text(encoding="utf-8"))
        boundary_features = boundary_doc.get("features", [])
        if not isinstance(boundary_features, list) or not boundary_features:
            return None
        rings: list[list[tuple[float, float]]] = []
        for feature in boundary_features:
            if not isinstance(feature, dict) or not isinstance(feature.get("geometry"), dict):
                continue
            for ring in _rings(feature["geometry"]):
                coordinates = [
                    (float(coord[0]), float(coord[1]))
                    for coord in ring
                    if isinstance(coord, (list, tuple))
                    and len(coord) >= 2
                    and math.isfinite(float(coord[0]))
                    and math.isfinite(float(coord[1]))
                ]
                if len(coordinates) >= 3:
                    rings.append(coordinates)
        if not rings:
            return None
        all_coords = [coordinate for ring in rings for coordinate in ring]
        bounds = (
            min(lon for lon, _ in all_coords),
            min(lat for _, lat in all_coords),
            max(lon for lon, _ in all_coords),
            max(lat for _, lat in all_coords),
        )
        path_parts: list[str] = []
        for pilot_ring in rings:
            projected = [_project(lon, lat, bounds) for lon, lat in pilot_ring]
            commands = [f"M{projected[0][0]} {projected[0][1]}"]
            commands.extend(f"L{x} {y}" for x, y in projected[1:])
            path_parts.append(" ".join(commands) + " Z")
        points: list[MapPoint] = []
        facility_count = 0
        facilities_doc = json.loads((directory / "facilities.geojson").read_text(encoding="utf-8"))
        facility_features = facilities_doc.get("features", [])
        colors = {"hospital": "#1D4ED8", "clinic": "#2563EB", "doctor": "#3B82F6"}
        evidence = load_accessibility_evidence(_PILOT_STUDY_AREA_ID)
        included_categories = (
            set(evidence.facility_categories) if evidence is not None else None
        )
        if isinstance(facility_features, list):
            for feature in facility_features:
                if not isinstance(feature, dict) or not isinstance(feature.get("properties"), dict):
                    continue
                props = feature["properties"]
                try:
                    lon = float(props.get("longitude"))
                    lat = float(props.get("latitude"))
                except (TypeError, ValueError):
                    continue
                if not (math.isfinite(lon) and math.isfinite(lat)):
                    continue
                if not (-180.0 <= lon <= 180.0 and -90.0 <= lat <= 90.0):
                    continue
                facility_type = str(props.get("facility_type") or "unspecified").strip()
                if included_categories is not None and facility_type not in included_categories:
                    continue
                facility_count += 1
                if not (bounds[0] <= lon <= bounds[2] and bounds[1] <= lat <= bounds[3]):
                    continue
                raw_name = str(props.get("name", "")).strip()
                if raw_name in ("", "nan", "None"):
                    raw_name = "Unnamed mapped facility"
                x, y = _project(lon, lat, bounds)
                points.append(
                    MapPoint(
                        x=x,
                        y=y,
                        color=colors.get(facility_type, "#38BDF8"),
                        name=raw_name,
                        facility_type=facility_type,
                    )
                )
        population = evidence.total_valid_population if evidence is not None else None
        population_year = (
            evidence.population_reference_year if evidence is not None else None
        )
        row = evidence.row_for(30) if evidence is not None else None
        coverage = row.coverage_percent if row is not None else None
        threshold_minutes = row.threshold_minutes if row is not None else None
        covered_population = row.covered_population if row is not None else None
        outside_population = (
            row.population_outside_threshold if row is not None else None
        )
        reachable_beyond_population = (
            row.reachable_beyond_threshold_population if row is not None else None
        )
        unreachable_population = (
            row.unreachable_population if row is not None else None
        )
        unsnapped_population = row.unsnapped_population if row is not None else None
        priority_screen = (
            100.0 * outside_population / population
            if outside_population is not None
            and population is not None
            and population > 0
            else None
        )
        if evidence is not None and evidence.included_facility_count is not None:
            facility_count = evidence.included_facility_count
        layer_status = (
            ("Study-area boundary", "Validated source"),
            ("Modeled population distribution", "Modeled estimate"),
            ("Existing mapped facilities", "Mapped records"),
            ("Modeled travel-time accessibility", "Modeled estimate"),
            ("Priority Areas screen", "Modeled screen"),
        )
    except Exception:
        logger.info("Landing intelligence preview has no readable validated pilot data", exc_info=True)
        return None

    observations: list[tuple[str, str, str]] = []
    region_count = 0
    country_count = 0
    try:
        context = get_health_burden_context(study_area_id=_PILOT_STUDY_AREA_ID)
        region_count = len(context.parent_region_observations)
        country_count = len(context.country_observations)
        observations = [
            (
                _human_label(obs.condition_id),
                f"{obs.value:,.0f} {obs.unit}" if obs.value is not None else "Not reported",
                obs.period.label,
            )
            for obs in context.study_area_observations[:4]
        ]
    except Exception:
        logger.info("Landing burden preview unavailable", exc_info=True)

    return LandingIntelligence(
        region=pilot.administrative_region or pilot.country_name,
        country=pilot.country_name,
        boundary_path=" ".join(path_parts),
        points=tuple(points),
        population=population,
        population_year=population_year,
        coverage=coverage,
        priority_screen=priority_screen,
        threshold_minutes=threshold_minutes,
        facility_count=facility_count,
        layer_status=layer_status,
        covered_population=covered_population,
        outside_population=outside_population,
        unreachable_population=unreachable_population,
        unsnapped_population=unsnapped_population,
        observations=tuple(observations),
        region_context_count=region_count,
        country_context_count=country_count,
        facility_categories=(
            evidence.facility_categories if evidence is not None else ()
        ),
        population_dataset=(
            evidence.population_dataset_label if evidence is not None else "Unavailable"
        ),
        analysis_id=evidence.analysis_id if evidence is not None else None,
        analysis_timestamp=evidence.created_at if evidence is not None else None,
        reachable_beyond_population=reachable_beyond_population,
    )

def _number(value: float | None, decimals: int = 0) -> str:
    if value is None:
        return "Unavailable"
    return f"{value:,.{decimals}f}"


def _map_svg(intel: LandingIntelligence, *, compact: bool = False) -> str:
    title = (
        f"Validated {escape(intel.region)} study-area boundary with "
        f"{len(intel.points)} mapped facility locations"
    )
    dots = "".join(
        f'<circle class="hr-map-dot" cx="{point.x}" cy="{point.y}" r="4.1" '
        f'fill="{escape(point.color)}"><title>{escape(point.name)} · '
        f'{escape(point.facility_type)}</title></circle>'
        for point in intel.points
    )
    cls = "hero-map-svg hero-map-svg-compact" if compact else "hero-map-svg"
    return (
        f'<svg class="{cls}" viewBox="0 0 640 440" role="img" aria-label="{title}">'
        '<defs>'
        '<radialGradient id="hrMapGlow" cx="50%" cy="50%" r="55%">'
        '<stop offset="0%" stop-color="#2DD4BF" stop-opacity="0.24"/>'
        '<stop offset="100%" stop-color="#2DD4BF" stop-opacity="0"/>'
        "</radialGradient>"
        '<linearGradient id="hrRegionFill" x1="0" y1="0" x2="1" y2="1">'
        '<stop offset="0%" stop-color="#5EEAD4" stop-opacity="0.25"/>'
        '<stop offset="100%" stop-color="#0EA5E9" stop-opacity="0.10"/>'
        "</linearGradient>"
        '<pattern id="hrMapDots" width="22" height="22" patternUnits="userSpaceOnUse">'
        '<circle cx="1.2" cy="1.2" r="1" fill="#9FD8DF" fill-opacity="0.22"/>'
        "</pattern>"
        "</defs>"
        '<rect width="640" height="440" fill="url(#hrMapDots)"/>'
        '<ellipse cx="320" cy="226" rx="295" ry="200" fill="url(#hrMapGlow)"/>'
        f'<path d="{intel.boundary_path}" fill="url(#hrRegionFill)" '
        'stroke="#63E6D8" stroke-width="2.2" stroke-linejoin="round" '
        'vector-effect="non-scaling-stroke" class="hr-map-boundary"/>'
        f'<path d="{intel.boundary_path}" fill="none" stroke="#2DD4BF" '
        'stroke-width="10" stroke-opacity="0.10" stroke-linejoin="round"/>'
        f'<g class="hr-map-markers">{dots}</g>'
        "</svg>"
    )


def _readiness_html(summary: str, area_lines: tuple[str, ...]) -> str:
    lines = "".join(f'<li><span class="status-pulse" aria-hidden="true"></span>{escape(line)}</li>' for line in area_lines)
    return (
        '<div class="hero-readiness" role="status" aria-label="Platform data readiness">'
        '<span class="hero-readiness-label">Live readiness</span>'
        f'<p class="hero-readiness-summary">{escape(summary)}</p>'
        + (f'<ul class="hero-readiness-areas">{lines}</ul>' if lines else "")
        + "</div>"
    )


def _hero_html(intel: LandingIntelligence | None, readiness: str, area_lines: tuple[str, ...]) -> str:
    if intel is not None:
        map_html = (
            '<div class="hero-map-card">'
            '<div class="hero-map-top">'
            f'<span class="hero-map-place"><span class="hero-map-pin"></span>{escape(intel.region)}, '
            f'{escape(intel.country)}</span>'
            '<span class="hero-pilot-chip">Validated pilot · Real data</span>'
            "</div>"
            + _map_svg(intel)
            + '<div class="map-float-card map-float-population"><span>Modeled population</span>'
            f'<strong>{_number(intel.population)}</strong>'
            f'<small>{escape(str(intel.population_year or "Latest available"))} estimate</small></div>'
            '<div class="map-float-card map-float-coverage"><span>Modeled coverage</span>'
            f'<strong>{_number(intel.coverage, 1)}%</strong>'
            f'<small>within {escape(str(intel.threshold_minutes or 30))} min travel time</small></div>'
            '<div class="hero-map-bottom">'
            f'<span><i class="legend-dot legend-dot-teal"></i>{intel.facility_count} mapped facilities</span>'
            '<span><i class="legend-dot legend-dot-line"></i>Study-area boundary</span>'
            "</div></div>"
        )
    else:
        map_html = (
            '<div class="hero-map-card hero-map-fallback">'
            '<div class="hero-map-top"><span class="hero-map-place">Healthcare intelligence map</span>'
            '<span class="hero-pilot-chip">Awaiting validated data</span></div>'
            '<div class="hero-map-empty-visual" aria-hidden="true">'
            '<span class="material-icons">map</span></div>'
            '<p class="hero-map-empty-copy">Validated map layers will appear here when a real '
            "study area is configured.</p></div>"
        )
    return (
        '<section class="hero-v2" aria-labelledby="hero-title">'
        '<div class="hero-aurora hero-aurora-one" aria-hidden="true"></div>'
        '<div class="hero-aurora hero-aurora-two" aria-hidden="true"></div>'
        '<div class="hero-grid">'
        '<div class="hero-copy">'
        '<div class="hero-eyebrow"><span class="eyebrow-dot"></span>Healthcare intelligence, mapped for action</div>'
        '<h1 id="hero-title" class="hero-title">See where healthcare is needed.'
        '<span>Understand where action matters most.</span></h1>'
        '<p class="hero-lede">HealthReach AI transforms healthcare, population, and geographic data '
        "into actionable intelligence for more equitable health systems.</p>"
        '<div class="hero-actions">'
        '<a class="hero-btn hero-btn-primary" href="/workspace">Explore the Platform'
        '<span class="material-icons" aria-hidden="true">arrow_forward</span></a>'
        '<a class="hero-btn hero-btn-ghost" href="#intelligence">Discover Health Intelligence</a>'
        "</div>"
        '<p class="hero-trust"><span class="material-icons" aria-hidden="true">verified_user</span>'
        "Validated data. Explicit provenance. Permission-aware AI.</p>"
        + _readiness_html(readiness, area_lines)
        + "</div>"
        + f'<div class="hero-visual">{map_html}</div>'
        "</div></section>"
    )


def _preview_html(intel: LandingIntelligence | None) -> str:
    if intel is None:
        return (
            '<section id="platform" class="lp-section lp-preview-section">'
            '<div class="lp-section-inner"><div class="lp-section-heading">'
            '<span class="lp-kicker">Interactive preview</span>'
            '<h2>One map. Every decision in context.</h2>'
            '<p>The live workspace activates as soon as validated study-area data is configured.</p>'
            "</div></div></section>"
        )
    layers = "".join(
        f'<div class="mini-layer"><span class="mini-check">✓</span><span>{escape(label)}</span>'
        f'<small>{escape(status)}</small></div>'
        for label, status in intel.layer_status
    )
    observations = "".join(
        f'<li><span>{escape(label)}</span><strong>{escape(value)}</strong><small>{escape(period)}</small></li>'
        for label, value, period in intel.observations
    ) or '<li class="mini-empty">No study-area observations are available.</li>'
    def share(count: float | None) -> float:
        if count is None or not intel.population:
            return 0.0
        return max(0.0, min(100.0, count / intel.population * 100.0))

    screen_rows = (
        (f"Within the modeled {intel.threshold_minutes or '—'}-minute threshold", intel.covered_population),
        ("Reachable beyond threshold", intel.reachable_beyond_population),
        ("Network-unreachable", intel.unreachable_population),
        ("Unsnapped or unconnected", intel.unsnapped_population),
    )
    screen_components = "".join(
        '<div class="mini-dim"><div>'
        f"<span>{escape(label)}</span><small>{_number(count)} modeled people</small></div>"
        f'<div class="mini-track"><i style="width:{share(count):.1f}%"></i></div>'
        f"<b>{share(count):.1f}%</b></div>"
        for label, count in screen_rows
        if count is not None
    )
    threshold_label = escape(str(intel.threshold_minutes or 30))
    return (
        '<section id="platform" class="lp-section lp-preview-section">'
        '<div class="lp-section-inner">'
        '<div class="lp-section-heading lp-centered">'
        '<span class="lp-kicker">Interactive preview</span>'
        '<h2>One map. Every decision in context.</h2>'
        '<p>Move from a mapped signal to the evidence behind it — without leaving the geography.</p>'
        "</div>"
        '<div class="preview-tabs" role="tablist" aria-label="Platform preview modes">'
        '<button type="button" class="preview-tab is-active" role="tab" id="tab-explore" '
        'aria-selected="true" aria-controls="panel-explore" data-preview-tab="explore">'
        '<span class="material-icons" aria-hidden="true">map</span>Explore the map</button>'
        '<button type="button" class="preview-tab" role="tab" id="tab-priorities" '
        'aria-selected="false" aria-controls="panel-priorities" data-preview-tab="priorities">'
        '<span class="material-icons" aria-hidden="true">insights</span>Prioritize</button>'
        '<button type="button" class="preview-tab" role="tab" id="tab-ask" '
        'aria-selected="false" aria-controls="panel-ask" data-preview-tab="ask">'
        '<span class="material-icons" aria-hidden="true">auto_awesome</span>Ask AI</button>'
        "</div>"
        '<div class="preview-frame">'
        '<div class="preview-browser"><span class="browser-dots"><i></i><i></i><i></i></span>'
        '<span class="browser-address"><span class="material-icons" aria-hidden="true">lock</span>'
        f'healthreach.ai/map · {escape(intel.region)}</span></div>'
        '<div class="preview-app">'
        '<div class="preview-rail" aria-hidden="true"><span class="material-icons active">explore</span>'
        '<span class="material-icons">layers</span><span class="material-icons">insights</span>'
        '<span class="material-icons">auto_awesome</span></div>'
        '<div class="preview-stage">'
        '<div class="preview-search" aria-hidden="true"><span class="material-icons">search</span>'
        f'<span>Explore {escape(intel.region)} health intelligence</span></div>'
        '<div class="preview-panel is-active" id="panel-explore" role="tabpanel" aria-labelledby="tab-explore" data-preview-panel="explore">'
        '<div class="mini-drawer"><span class="mini-drawer-title">Map layers</span>'
        + layers
        + "</div>"
        '<div class="mini-map">'
        + _map_svg(intel, compact=True)
        + '<span class="mini-map-caption"><i></i>Actual validated pilot geography</span></div>'
        "</div>"
        '<div class="preview-panel" id="panel-priorities" role="tabpanel" aria-labelledby="tab-priorities" data-preview-panel="priorities" hidden>'
        '<div class="mini-priority">'
        f'<span class="mini-eyebrow">Population accessibility screen · {escape(intel.region)}</span>'
        '<div class="mini-score-row"><strong>'
        f'{_number(intel.priority_screen, 1)}<small>%</small></strong>'
        f'<span class="mini-status">Outside the modeled {threshold_label}-minute threshold</span></div>'
        f'<p class="mini-note">Population outside the modeled {threshold_label}-minute accessibility '
        'threshold to mapped facilities. This is a population-cell accessibility screen — not a '
        'clinical risk score or confirmed medical deprivation. The full Health Priority Index, '
        'weighting scenarios, and sensitivity analysis are available inside the workspace.</p>'
        f'<div class="mini-dims">{screen_components}</div>'
        "</div>"
        '<div class="mini-evidence"><span class="mini-eyebrow">What the screen shows</span>'
        '<ul class="mini-sensitivity">'
        f'<li><span>Total modeled population</span><strong>{_number(intel.population)}</strong></li>'
        f'<li><span>Within {threshold_label} minutes</span><strong>{_number(intel.covered_population)}</strong></li>'
        f'<li><span>Outside the modeled {threshold_label}-minute threshold</span><strong>{_number(intel.priority_screen, 1)}%</strong></li>'
        f'<li><span>Population dataset</span><strong>{escape(intel.population_dataset)}</strong></li>'
        f'<li><span>Facility categories</span><strong>{escape(", ".join(intel.facility_categories) or "Unavailable")}</strong></li>'
        f'<li><span>Analysis ID</span><strong>{escape(intel.analysis_id or "Unavailable")}</strong></li>'
        f'<li><span>Analysis timestamp</span><strong>{escape(intel.analysis_timestamp or "Unavailable")}</strong></li>'
        "</ul>"
        '<span class="mini-eyebrow mini-spaced">Study-area notified cases</span>'
        f'<ul class="mini-observations">{observations}</ul>'
        f'<p class="mini-footnote">Regional context: {intel.region_context_count} records. '
        f'National context: {intel.country_context_count} records. Shown at their own level; never downscaled.</p>'
        "</div></div>"
        '<div class="preview-panel" id="panel-ask" role="tabpanel" aria-labelledby="tab-ask" data-preview-panel="ask" hidden>'
        '<div class="mini-chat">'
        '<span class="mini-eyebrow">Contextual intelligence companion</span>'
        '<h3>Ask better questions of the evidence.</h3>'
        '<div class="mini-prompt-list">'
        '<span class="mini-prompt">Why is this area a priority?</span>'
        '<span class="mini-prompt">Which populations have the poorest access?</span>'
        '<span class="mini-prompt">What information is missing?</span>'
        '<span class="mini-prompt">How does priority change under another weighting scenario?</span>'
        "</div>"
        '<div class="mini-assistant-note"><span class="material-icons" aria-hidden="true">shield</span>'
        "<div><strong>Grounded in registered tools and your authorized context.</strong>"
        "<p>Sign in to ask the live assistant. Answers surface evidence, sources, and limitations — "
        "and never bypass permissions or invent results.</p></div></div>"
        "</div></div>"
        "</div></div></div>"
        '<div class="preview-cta-row"><a href="/workspace" class="lp-text-cta">Open the live workspace '
        '<span class="material-icons" aria-hidden="true">arrow_forward</span></a>'
        '<span>Preview uses live values from the validated pilot dataset.</span></div>'
        "</div></div></section>"
    )


def _capabilities_html() -> str:
    items = (
        (
            "01",
            "travel_explore",
            "See access, not just facilities",
            "Explore mapped facilities, modeled population, and travel-time coverage on one living map. Switch layers to see what changes.",
            "Accessibility · Facilities · Population",
        ),
        (
            "02",
            "monitor_heart",
            "Read health burden in context",
            "Observed notifications, survey estimates, and modeled rates stay at their true geographic level — never projected onto local cells.",
            "Observed · Estimated · Modeled",
        ),
        (
            "03",
            "insights",
            "Make priorities explainable",
            "The Health Priority Index combines available dimensions, shows missing inputs, and tests conclusions against alternative weightings.",
            "Priority index · Sensitivity · Data gaps",
        ),
        (
            "04",
            "inventory_2",
            "Plan with evidence in view",
            "Reopen validated planning scenarios, distinguish existing facilities from hypothetical candidates, and ask grounded questions as you go.",
            "Resource planning · AI Assistant",
        ),
    )
    cards = "".join(
        f'<article class="capability"><div class="capability-top"><span class="capability-number">{n}</span>'
        f'<span class="capability-icon material-icons" aria-hidden="true">{icon}</span></div>'
        f'<h3>{title}</h3><p>{copy}</p><span class="capability-tags">{tags}</span></article>'
        for n, icon, title, copy, tags in items
    )
    return (
        '<section id="capabilities" class="lp-section lp-capabilities">'
        '<div class="lp-section-inner">'
        '<div class="lp-section-heading">'
        '<span class="lp-kicker">Implemented modules</span>'
        '<h2>From signal to decision, without losing the thread.</h2>'
        '<p>Four connected capabilities replace disconnected dashboards. Every view keeps its provenance, '
        "geographic scope, and uncertainty within reach.</p>"
        "</div>"
        f'<div class="capability-grid-v2">{cards}</div>'
        '<p class="lp-disclaimer"><span class="material-icons" aria-hidden="true">info</span>'
        "Catalog validation does not establish facility operations, service capacity, or real-world access. "
        "HealthReach AI supports planning judgement; it does not replace field validation.</p>"
        "</div></section>"
    )


def _how_html() -> str:
    steps = (
        ("Explore", "Start with the map.", "Open your study area and orient yourself with validated boundaries and mapped facilities."),
        ("Understand", "Bring the situation into focus.", "Layer population, travel-time access, and health burden while keeping data status visible."),
        ("Prioritize", "Interrogate the score.", "See available dimensions, missing evidence, weighting choices, and sensitivity together."),
        ("Act & ask", "Explore options with context.", "Test planning scenarios, inspect persisted solutions, and ask the assistant to cite its evidence."),
    )
    items = "".join(
        f'<li class="how-step"><span class="how-index">{idx}</span><div><span class="how-verb">{title}</span>'
        f'<h3>{heading}</h3><p>{copy}</p></div></li>'
        for idx, (title, heading, copy) in enumerate(steps, start=1)
    )
    return (
        '<section id="how-it-works" class="lp-section lp-how">'
        '<div class="lp-section-inner">'
        '<div class="lp-section-heading lp-centered">'
        '<span class="lp-kicker">How it works</span>'
        '<h2>A clear path from geography to action.</h2>'
        "</div>"
        f'<ol class="how-grid">{items}</ol>'
        '<div class="how-cta"><a href="/workspace" class="lp-text-cta">Start exploring '
        '<span class="material-icons" aria-hidden="true">arrow_forward</span></a></div>'
        "</div></section>"
    )


def _vision_html() -> str:
    return (
        '<section class="lp-section lp-vision">'
        '<div class="lp-section-inner lp-vision-grid">'
        '<div><span class="lp-kicker lp-kicker-light">International by design</span>'
        '<h2>Built for one study area.<br>Ready for many.</h2>'
        '<p>HealthReach AI begins with a validated pilot in Azilal, Morocco. The platform is constructed '
        "around reusable study-area configuration, not country-specific assumptions.</p>"
        '<a href="#trust" class="lp-text-cta lp-text-cta-light">See how evidence is protected '
        '<span class="material-icons" aria-hidden="true">arrow_downward</span></a></div>'
        '<div class="vision-principles">'
        '<div class="vision-item"><span class="material-icons" aria-hidden="true">public</span>'
        '<div><h3>Every geography is configured independently</h3><p>Boundaries, thresholds, CRS, travel mode, and data sources belong to the study area.</p></div></div>'
        '<div class="vision-item"><span class="material-icons" aria-hidden="true">rule</span>'
        '<div><h3>No country is assumed available</h3><p>A geography becomes explorable only when its catalog data is validated and access is granted.</p></div></div>'
        '<div class="vision-item"><span class="material-icons" aria-hidden="true">language</span>'
        '<div><h3>One product language, many territories</h3><p>Terminology stays neutral and workflows remain portable across health systems.</p></div></div>'
        "</div></div></section>"
    )


def _trust_html() -> str:
    pillars = (
        ("verified", "Provenance first", "Sources, versions, timestamps, checksums, and analysis identifiers travel with the results."),
        ("balance", "Uncertainty made visible", "Observed, estimated, modeled, synthetic, and historical data are labelled distinctly. Missing inputs stay missing."),
        ("admin_panel_settings", "Permissions by design", "Authentication, role-based access, organization isolation, and tool authorization remain enforced end to end."),
        ("fact_check", "Human judgement stays central", "Scores are decision support, not diagnoses. Planning candidates are hypothetical until reviewed and field-validated."),
    )
    items = "".join(
        f'<article class="trust-pillar"><span class="trust-icon material-icons" aria-hidden="true">{icon}</span>'
        f'<h3>{title}</h3><p>{copy}</p></article>'
        for icon, title, copy in pillars
    )
    return (
        '<section id="trust" class="lp-section lp-trust">'
        '<div class="lp-section-inner">'
        '<div class="lp-section-heading">'
        '<span class="lp-kicker">Trust, evidence & transparency</span>'
        '<h2>Confidence comes from what you can verify.</h2>'
        '<p>HealthReach AI is designed for decisions where the quality of the evidence matters as much as the answer.</p>'
        "</div>"
        f'<div class="trust-grid">{items}</div>'
        "</div></section>"
    )


def _final_html() -> str:
    return (
        '<section class="lp-final">'
        '<div class="lp-final-inner">'
        '<span class="lp-kicker lp-kicker-light">HealthReach AI</span>'
        '<h2>Bring evidence closer to where care is needed.</h2>'
        '<p>Explore validated data, understand the gaps, and move from insight to a defensible plan.</p>'
        '<div class="hero-actions lp-final-actions">'
        '<a class="hero-btn hero-btn-primary" href="/workspace">Explore the Platform'
        '<span class="material-icons" aria-hidden="true">arrow_forward</span></a>'
        '<a class="hero-btn hero-btn-ghost" href="/login">Sign in to your workspace</a>'
        "</div></div></section>"
    )


def render_landing_page(
    *,
    readiness_summary: str,
    area_lines: tuple[str, ...],
    show_pilot_preview: bool,
) -> None:
    """Render the public HealthReach AI landing page using real readiness data."""
    intel = load_landing_intelligence() if show_pilot_preview else None
    render_public_header()
    with ui.element("main").classes("landing-v2"):
        ui.html(_hero_html(intel, readiness_summary, area_lines), sanitize=False).classes("lp-block")
        ui.html(_preview_html(intel), sanitize=False).classes("lp-block")
        ui.html(_capabilities_html(), sanitize=False).classes("lp-block")
        ui.html(_how_html(), sanitize=False).classes("lp-block")
        ui.html(_vision_html(), sanitize=False).classes("lp-block")
        ui.html(_trust_html(), sanitize=False).classes("lp-block")
        ui.html(_final_html(), sanitize=False).classes("lp-block")
    render_public_footer()
