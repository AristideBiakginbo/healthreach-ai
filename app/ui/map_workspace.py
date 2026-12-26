# ruff: noqa: E501
"""Map-first HealthReach workspace (/map).

This page is a presentation layer over the existing validated map bundle,
priority engine, health-burden context service, and authorized persistence.
It never computes accessibility itself and never invents unsupported fields.
"""

from __future__ import annotations

import html
import logging
from typing import cast
from urllib.parse import urlencode

from nicegui import ui

from app.auth.models import Principal
from app.auth.store import can_access_study_area
from app.health_burden.catalog import load_health_burden_catalog
from app.health_burden.schemas import HealthBurdenContextResponse, ServiceAvailability
from app.health_burden.service import get_health_burden_context
from app.priority.engine import compute_health_priority
from app.priority.schemas import HealthPriorityRequest, HealthPriorityResult
from app.ui import health_map as health_map_ui
from app.ui.components import render_brand_lockup, render_empty_state
from app.ui.health_map import (
    build_layer_toggle_js,
    build_leaflet_init_js,
    classification_badge_class,
    configure_basemap,
    layer_status_label,
)
from app.ui.health_map_service import (
    LAYER_IDS,
    HealthMapBundle,
    LayerStatus,
    load_health_map_bundle,
)
from app.ui.resource_planning_service import json_for_map
from app.ui.shell import (
    render_global_search,
    render_map_controls,
    render_map_rail,
    render_user_menu,
)
from app.ui.theme import apply_theme

logger = logging.getLogger(__name__)

_LAYER_ORDER: tuple[str, ...] = (
    "boundary",
    "population",
    "accessibility",
    "priority",
    "facilities",
    "optimization",
)


def _map_url(
    study_area_id: str,
    threshold: int | None = None,
    solution_id: str | None = None,
) -> str:
    params: dict[str, str] = {"study_area_id": study_area_id}
    if threshold is not None:
        params["threshold"] = str(threshold)
    if solution_id is not None:
        params["solution_id"] = solution_id
    return f"/map?{urlencode(params)}"


def _indicator_items() -> list[dict[str, object]]:
    items: list[dict[str, object]] = []
    try:
        catalog = load_health_burden_catalog()
    except Exception:
        logger.info("Health-burden catalog unavailable for search suggestions", exc_info=True)
        return items
    for indicator in catalog.indicators:
        classification = indicator.statistic_classification.value.replace("_", " ")
        items.append(
            {
                "kind": "Indicator",
                "label": indicator.name,
                "meta": f"{indicator.unit} · {classification}",
                "url": (
                    f"/health-burden?level=country&classification=all"
                    f"&condition_id={indicator.condition_id}"
                ),
            }
        )
    return items


def _search_items(
    areas: tuple[object, ...],
    selected_area: object | None,
    bundle: HealthMapBundle | None,
    threshold: int | None,
) -> list[dict[str, object]]:
    """Build suggestions strictly from configured places and current data."""
    items: list[dict[str, object]] = []
    seen_countries: set[str] = set()
    for raw_area in areas:
        area_id = str(getattr(raw_area, "study_area_id", ""))
        if not area_id:
            continue
        country = str(getattr(raw_area, "country_name", ""))
        region = str(getattr(raw_area, "administrative_region", "") or country)
        iso = str(getattr(raw_area, "iso_country_code", ""))
        items.append(
            {
                "kind": "Study area",
                "label": region,
                "meta": f"{country} · {area_id}",
                "url": _map_url(area_id),
            }
        )
        if iso not in seen_countries:
            seen_countries.add(iso)
            items.append(
                {
                    "kind": "Country",
                    "label": country,
                    "meta": f"{iso} · Configured study areas",
                    "url": _map_url(area_id),
                }
            )
    facilities: list[dict[str, object]] = []
    if bundle is not None:
        raw_facilities = bundle.geojson.get("facilities", {}).get("features", [])
        if isinstance(raw_facilities, list):
            for feature in raw_facilities:
                if not isinstance(feature, dict):
                    continue
                props = feature.get("properties")
                geometry = feature.get("geometry")
                if not isinstance(props, dict) or not isinstance(geometry, dict):
                    continue
                coords = geometry.get("coordinates")
                if not isinstance(coords, (list, tuple)) or len(coords) < 2:
                    continue
                index = int(props.get("index", len(facilities)))
                longitude, latitude = float(coords[0]), float(coords[1])
                name = str(props.get("name", "Unnamed mapped facility"))
                facility_type = str(props.get("facility_type", "unspecified"))
                facilities.append(
                    {
                        "index": index,
                        "name": name,
                        "facility_type": facility_type,
                        "latitude": latitude,
                        "longitude": longitude,
                    }
                )
                items.append(
                    {
                        "kind": "Facility",
                        "label": name,
                        "meta": (
                            f"{facility_type.replace('_', ' ').title()} · Mapped location · "
                            f"{latitude:.3f}, {longitude:.3f}"
                        ),
                        "action": "facility",
                        "facilityIndex": index,
                    }
                )
    items.extend(_indicator_items())
    if selected_area is not None and bundle is not None:
        area_id = str(getattr(selected_area, "study_area_id", ""))
        region = str(getattr(selected_area, "administrative_region", "") or area_id)
        selected_threshold = bundle.selected_threshold_minutes or threshold
        priority_url = f"/health-priority?study_area_id={area_id}"
        if selected_threshold:
            priority_url += f"&threshold={selected_threshold}"
        items.extend(
            [
                {
                    "kind": "Analysis",
                    "label": "Health Priority assessment",
                    "meta": f"Explainable weighted index · {region}",
                    "url": priority_url,
                },
                {
                    "kind": "Analysis",
                    "label": "Health burden context",
                    "meta": f"Observed, estimated, and modeled observations · {region}",
                    "url": f"/health-burden?study_area_id={area_id}&level=study_area",
                },
                {
                    "kind": "Analysis",
                    "label": "Population accessibility screen",
                    "meta": f"Persisted equity-priority results · {region}",
                    "url": (
                        f"/priority?study_area_id={area_id}"
                        f"&threshold_minutes={selected_threshold or 30}"
                    ),
                },
                {
                    "kind": "Analysis",
                    "label": "Resource Planning scenarios",
                    "meta": "Validated baseline, candidate sets, and persisted solutions",
                    "url": f"/resource-planning?study_area_id={area_id}",
                },
                {
                    "kind": "Analysis",
                    "label": "AI Assistant",
                    "meta": "Ask evidence-grounded questions about this study area",
                    "url": f"/assistant?study_area_id={area_id}",
                },
            ]
        )
    return items


def _facility_payload(bundle: HealthMapBundle | None) -> list[dict[str, object]]:
    if bundle is None:
        return []
    raw_facilities = bundle.geojson.get("facilities", {}).get("features", [])
    if not isinstance(raw_facilities, list):
        return []
    facilities: list[dict[str, object]] = []
    for idx, feature in enumerate(raw_facilities):
        if not isinstance(feature, dict):
            continue
        props = feature.get("properties")
        geometry = feature.get("geometry")
        if not isinstance(props, dict) or not isinstance(geometry, dict):
            continue
        coords = geometry.get("coordinates")
        if not isinstance(coords, (list, tuple)) or len(coords) < 2:
            continue
        facilities.append(
            {
                "index": int(props.get("index", idx)),
                "name": str(props.get("name", "Unnamed mapped facility")),
                "facility_type": str(props.get("facility_type", "unspecified")),
                "latitude": float(coords[1]),
                "longitude": float(coords[0]),
            }
        )
    return facilities


def _render_kpi_strip(bundle: HealthMapBundle) -> None:
    population = (
        f"{bundle.modeled_population_total:,.0f}"
        if bundle.modeled_population_total is not None
        else "Unavailable"
    )
    population_note = (
        f"Modeled estimate ({bundle.population_reference_year})"
        if bundle.population_reference_year
        else "Modeled estimate, not census"
    )
    evidence = bundle.accessibility_evidence
    coverage_row = (
        evidence.row_for(bundle.selected_threshold_minutes) if evidence is not None else None
    )
    if evidence is not None and evidence.included_facility_count is not None:
        facilities = f"{evidence.included_facility_count:,}"
        facility_note = "Included: " + (", ".join(evidence.facility_categories) or "Unavailable")
    else:
        facility_total = sum(bundle.facility_type_counts.values())
        facilities = f"{facility_total:,}" if facility_total > 0 else "Unavailable"
        facility_note = (
            ", ".join(
                f"{key}: {value}" for key, value in sorted(bundle.facility_type_counts.items())
            )
            if bundle.facility_type_counts
            else "No mapped coordinates"
        )
    if evidence is None:
        coverage = "Unavailable"
        coverage_note = "Analytical provenance unavailable or inconsistent"
    elif coverage_row is not None and coverage_row.coverage_percent is not None:
        coverage = f"{coverage_row.coverage_percent:.1f}%"
        analysis_ref = bundle.accessibility_analysis_id[:8] if bundle.accessibility_analysis_id else ""
        coverage_note = (
            f"Modeled within {coverage_row.threshold_minutes} min · {analysis_ref}"
        )
    elif bundle.accessibility_status == LayerStatus.STALE:
        coverage = "Stale"
        coverage_note = "Source data or config changed"
    else:
        coverage = "Unavailable"
        coverage_note = "No verified coverage row for this threshold"
    if evidence is None:
        priority = "Unavailable"
        priority_note = "Analytical provenance unavailable or inconsistent"
    elif (
        coverage_row is not None
        and coverage_row.population_outside_threshold is not None
        and coverage_row.total_valid_population is not None
        and coverage_row.total_valid_population > 0
    ):
        outside_percent = (
            100.0
            * coverage_row.population_outside_threshold
            / coverage_row.total_valid_population
        )
        priority = f"{outside_percent:.1f}%"
        priority_note = (
            f"Population outside the modeled {coverage_row.threshold_minutes}-minute "
            "accessibility threshold"
        )
    elif bundle.priority_status == LayerStatus.STALE:
        priority = "Stale"
        priority_note = "Out of date with current sources"
    else:
        priority = "Unavailable"
        priority_note = "Requires current cell outputs"
    cards = (
        ("Modeled population", population, population_note),
        ("Mapped facilities", facilities, facility_note),
        ("Modeled coverage", coverage, coverage_note),
        ("Population outside modeled threshold", priority, priority_note),
    )
    with ui.element("section").props('aria-label="Study-area summary"').classes(
        "context-section context-snapshot"
    ):
        ui.label("Study-area snapshot").classes("context-section-label")
        with ui.element("div").classes("context-kpi-grid"):
            for title, value, note in cards:
                with ui.element("div").classes("context-kpi"):
                    ui.label(title).classes("context-kpi-label")
                    ui.label(value).classes("context-kpi-value")
                    ui.label(note).classes("context-kpi-note")


def _render_solution_selector(bundle: HealthMapBundle) -> None:
    compatible = [item for item in bundle.optimization_solutions if item.compatible]
    with ui.element("section").classes("hmap-panel"):
        ui.label("Resource Planning solution").classes("hmap-panel-heading")
        if compatible:
            options = {item.solution_id: item.display_label for item in compatible}
            ui.select(
                options=options,
                value=bundle.selected_solution_id,
                on_change=lambda event: ui.navigate.to(
                    _map_url(
                        bundle.study_area.study_area_id,
                        bundle.selected_threshold_minutes,
                        str(event.value),
                    )
                )
                if event.value and str(event.value) != bundle.selected_solution_id
                else None,
            ).props('dense outlined aria-label="Select persisted planning solution"').classes(
                "w-full"
            )
            chosen = next(
                (item for item in compatible if item.solution_id == bundle.selected_solution_id),
                None,
            )
            if chosen is not None:
                if chosen.is_historical:
                    with ui.element("div").classes("hmap-inline-warn"):
                        ui.icon("history").props("aria-hidden=true")
                        ui.label(chosen.status_note)
                ui.label(
                    f"Hypothetical sites only · +{chosen.newly_covered_population:,.0f} "
                    "modeled pop. vs. its own baseline."
                ).classes("hmap-supporting-copy")
                ui.link(
                    "Open in Resource Planning",
                    f"/resource-planning?solution_id={chosen.solution_id}"
                    f"&study_area_id={bundle.study_area.study_area_id}",
                ).classes("text-link")
        if bundle.incompatible_solution_count:
            ui.label(
                f"{bundle.incompatible_solution_count} persisted solution(s) excluded "
                "due to checksum mismatch or integrity failure."
            ).classes("hmap-layer-note")


def _render_provenance_and_limitations(bundle: HealthMapBundle) -> None:
    with ui.element("details").classes("context-disclosure"):
        with ui.element("summary"):
            ui.label("Provenance and analysis status")
        with ui.element("div").classes("context-disclosure-body"):
            for label, value in bundle.provenance_items:
                with ui.element("div").classes("hmap-prov-row"):
                    ui.label(label).classes("hmap-prov-label")
                    ui.label(value).classes("hmap-prov-value")
    with ui.element("details").classes("context-disclosure"):
        with ui.element("summary"):
            ui.label("Data rules and limitations")
        with ui.element("div").classes("context-disclosure-body"):
            for item in bundle.limitations:
                ui.label(item).classes("hmap-limitation-item")


def _render_priority_section(result: HealthPriorityResult) -> None:
    with ui.element("section").classes("context-section"):
        with ui.element("div").classes("context-section-label"):
            ui.icon("insights").props("aria-hidden=true")
            ui.label("Health priority index")
        score = result.overall_score
        badge_cls = "hmap-badge-ok" if not result.is_partial_score and score is not None else "hmap-badge-warn"
        with ui.element("div").classes("priority-summary"):
            ring = ui.element("div").classes("score-ring" + ("" if score is not None else " unavailable"))
            if score is not None:
                ring.style(f"--score: {max(0.0, min(100.0, score)):.1f}")
                with ring:
                    ui.html(
                        f"<div><strong>{score:.1f}</strong><small>/ 100</small></div>",
                        sanitize=False,
                    )
            else:
                with ring:
                    ui.html("<div><strong>Unavailable</strong></div>", sanitize=False)
            with ui.element("div").classes("priority-summary-copy"):
                ui.label(result.status_label).classes(f"hmap-badge {badge_cls}")
                score_heading = (
                    "Re-normalized over available inputs"
                    if result.is_partial_score
                    else "Complete across all dimensions"
                    if score is not None
                    else "Assessment unavailable"
                )
                with ui.element("h3"):
                    ui.label(score_heading)
                ui.label(
                    f"{result.methodology_version} · {result.geographic_level} · "
                    f"{result.threshold_minutes} min threshold"
                ).classes("context-inline-meta")
        if result.reason:
            ui.label(result.reason).classes("context-reason")
        with ui.element("div").classes("dimension-list"):
            for dim in result.dimensions:
                normalized = dim.normalized_score
                with ui.element("div").classes("dimension-row"):
                    with ui.element("div").classes("dimension-name"):
                        ui.label(dim.label)
                        note = (
                            f"Weight {dim.effective_weight:.2f} · contribution "
                            f"{dim.weighted_contribution:.2f}"
                            if dim.weighted_contribution is not None
                            else dim.reason or "Not available; never converted to zero."
                        )
                        ui.label(note).classes("dimension-note")
                    ui.label(
                        f"{normalized:.1f}" if normalized is not None else "Unavailable"
                    ).classes("dimension-score" + (" unavailable" if normalized is None else ""))
                    with ui.element("div").classes(
                        "dimension-track" + (" unavailable" if normalized is None else "")
                    ):
                        if normalized is not None:
                            ui.element("i").style(
                                f"width: {max(0.0, min(100.0, normalized)):.1f}%"
                            )
        priority_url = (
            f"/health-priority?study_area_id={result.study_area_id}"
            f"&threshold={result.threshold_minutes}"
        )
        with ui.element("div").classes("context-link-row"):
            ui.link("Open Health Priority", priority_url).classes(
                "context-link context-link-primary"
            )
            ui.link("Sensitivity & methodology", f"{priority_url}#sensitivity").classes(
                "context-link"
            )


def _render_health_priority_card(study_area_id: str, threshold_minutes: int) -> None:
    try:
        result = compute_health_priority(
            HealthPriorityRequest(study_area_id=study_area_id, threshold_minutes=threshold_minutes)
        )
    except Exception:
        logger.warning("Could not compute Health Priority context for /map", exc_info=True)
        with ui.element("section").classes("context-section"):
            with ui.element("div").classes("context-section-label"):
                ui.icon("insights").props("aria-hidden=true")
                ui.label("Health priority index")
            ui.label(
                "A priority assessment is not available for this study area with the current inputs."
            ).classes("context-note")
        return
    _render_priority_section(result)


def _render_health_burden_context_card(study_area_id: str) -> None:
    """Display strictly level-separated health-burden context without downscaling."""
    try:
        burden: HealthBurdenContextResponse = get_health_burden_context(study_area_id=study_area_id)
    except Exception:
        logger.warning("Could not load health-burden context for /map", exc_info=True)
        with ui.element("section").classes("context-section"):
            with ui.element("div").classes("context-section-label"):
                ui.icon("monitor_heart").props("aria-hidden=true")
                ui.label("Health burden context (non-downscaled)")
            ui.label("Health burden context could not be loaded for this study area.").classes("context-note")
        return
    with ui.element("section").classes("context-section"):
        with ui.element("div").classes("context-section-label"):
            ui.icon("monitor_heart").props("aria-hidden=true")
            ui.label("Health burden context (non-downscaled)")
        if burden.status == ServiceAvailability.UNAVAILABLE:
            ui.label(
                burden.reason or "No persisted health-burden observations exist for this area."
            ).classes("context-note")
        else:
            if burden.study_area_observations:
                rows = []
                for obs in burden.study_area_observations[:5]:
                    label = obs.condition_id.replace("_", " ").title()
                    value = f"{obs.value:,.0f} {obs.unit}" if obs.value is not None else "Not reported"
                    rows.append(
                        "<li><span>"
                        + html.escape(label)
                        + "</span><strong>"
                        + html.escape(value)
                        + "</strong><small>"
                        + html.escape(obs.period.label)
                        + "</small></li>"
                    )
                ui.html('<ul class="context-observation-list">' + "".join(rows) + "</ul>", sanitize=False)
            else:
                ui.label("No study-area-level observations are available.").classes("context-note")
            with ui.element("div").classes("context-levels"):
                for count, level_label in (
                    (len(burden.study_area_observations), "Study-area observations"),
                    (len(burden.parent_region_observations), "Parent-region records"),
                    (len(burden.country_observations), "Country records"),
                ):
                    with ui.element("div").classes("context-level"):
                        ui.label(str(count)).classes("context-level-value")
                        ui.label(level_label).classes("context-level-label")
            ui.label(
                "Study-area, parent-region, and country indicators stay at their reported level. "
                "Regional and national rates are never projected onto local map cells."
            ).classes("context-note")
        ui.link(
            "Open Health Burden Workspace", f"/health-burden?study_area_id={study_area_id}"
        ).classes("context-link")


def _render_area_intelligence(bundle: HealthMapBundle, threshold_minutes: int) -> None:
    _render_kpi_strip(bundle)
    _render_health_priority_card(bundle.study_area.study_area_id, threshold_minutes)
    _render_health_burden_context_card(bundle.study_area.study_area_id)
    with ui.element("section").classes("context-section"):
        with ui.element("div").classes("context-section-label"):
            ui.icon("verified").props("aria-hidden=true")
            ui.label("Evidence & safeguards")
        _render_provenance_and_limitations(bundle)
        assistant_url = html.escape(
            f"/assistant?study_area_id={bundle.study_area.study_area_id}", quote=True
        )
        ui.html(
            f'<a class="ai-cta" href="{assistant_url}">'
            '<span class="material-icons" aria-hidden="true">auto_awesome</span>'
            "<div><strong>Ask AI about this area</strong>"
            "<small>Ask what is missing, why this area ranks, or how priorities shift.</small></div>"
            '<span class="material-icons" aria-hidden="true">arrow_forward</span></a>',
            sanitize=False,
        )


def _render_facility_template(study_area_id: str) -> None:
    """Render supported facility fields populated safely on marker selection."""
    ui.html(
        '<div class="facility-hero">'
        '<div class="facility-glyph"><span class="material-icons" aria-hidden="true">local_hospital</span></div>'
        '<div><h3 data-facility-field="name">Mapped facility</h3>'
        '<p data-facility-field="facility_type">Type unavailable</p></div></div>'
        '<dl class="facility-facts">'
        '<div class="facility-fact"><dt>Mapped location</dt>'
        '<dd><span data-facility-field="latitude">—</span>, <span data-facility-field="longitude">—</span></dd></div>'
        '<div class="facility-fact"><dt>Facility type (source)</dt>'
        '<dd data-facility-field="facility_type">—</dd></div>'
        '<div class="facility-fact"><dt>Data classification</dt>'
        '<dd data-facility-field="classification">—</dd></div>'
        '<div class="facility-fact"><dt>Operational verification</dt>'
        '<dd>Not verified</dd></div></dl>'
        '<div class="facility-verification"><span class="material-icons" aria-hidden="true">info</span>'
        '<span>This is a mapped community/source record. Service availability, staffing, capacity, '
        'and clinical suitability are not verified. Absence from the map does not prove that no '
        'healthcare service exists.</span></div>'
        '<p class="facility-provenance"><strong>Provenance.</strong> Persisted facilities.geojson '
        '(WGS84) for this study area, displayed through the existing map bundle. Coordinates are '
        'shown to four decimal places from the source point geometry.</p>'
        '<button type="button" class="facility-back" data-context-back>'
        '<span class="material-icons" aria-hidden="true">arrow_back</span>Back to area overview</button>'
        f'<a class="ai-cta" href="/assistant?study_area_id={study_area_id}">'
        '<span class="material-icons" aria-hidden="true">auto_awesome</span>'
        '<div><strong>Ask AI in study-area context</strong>'
        '<small>The assistant receives the study area, not unsupported facility claims.</small></div>'
        '<span class="material-icons" aria-hidden="true">arrow_forward</span></a>',
        sanitize=False,
    )


def register_health_map_page() -> None:
    """Register the map-first /map workspace."""

    @ui.page("/map")
    def health_map_page(
        study_area_id: str | None = None,
        threshold: int | None = None,
        solution_id: str | None = None,
    ) -> None:
        apply_theme()
        raw_principal = getattr(ui.context.client.request.state, "principal", None)
        principal = raw_principal if isinstance(raw_principal, Principal) else None
        try:
            areas = tuple(health_map_ui.list_study_areas())
        except Exception:
            logger.exception("Study-area registry could not be read for /map")
            areas = ()
        selected_area = health_map_ui.select_study_area(
            areas,
            study_area_id,
            health_map_ui.get_settings().preferred_real_pilot_study_area_id,
        )
        requested_area_missing = bool(
            study_area_id and not any(area.study_area_id == study_area_id for area in areas)
        )
        bundle: HealthMapBundle | None = None
        load_error: str | None = None
        if selected_area is not None:
            try:
                bundle = load_health_map_bundle(
                    selected_area.study_area_id,
                    selected_threshold_minutes=threshold,
                    selected_solution_id=solution_id,
                )
            except Exception:
                logger.exception(
                    "Could not assemble Health Intelligence Map for %s",
                    selected_area.study_area_id,
                )
                load_error = (
                    "Map data could not be loaded for this study area. "
                    "Inspect Data Explorer or Technical Status."
                )
        visible_layers: dict[str, bool] = (
            {
                layer_id: bundle.layers[layer_id].default_visible
                and bundle.layers[layer_id].can_display
                for layer_id in LAYER_IDS
            }
            if bundle is not None
            else {}
        )
        map_widget_ref: list[int] = []

        @ui.refreshable
        def render_legend() -> None:
            with ui.element("div").classes("legend-heading"):
                ui.label("Legend")
            if bundle is None:
                return
            active = [
                bundle.layers[lid]
                for lid in _LAYER_ORDER
                if visible_layers.get(lid, False) and bundle.layers[lid].can_display
            ]
            if not active:
                ui.label("No layers are currently visible.").classes("hmap-supporting-copy")
                return
            for meta in active:
                with ui.element("div").classes("hmap-legend-group"):
                    ui.label(meta.label).classes("hmap-legend-title")
                    with ui.element("div").classes("hmap-legend-items"):
                        for item in meta.legend_bins:
                            with ui.element("div").classes("hmap-legend-item"):
                                swatch_cls = "hmap-swatch"
                                if meta.layer_id == "boundary":
                                    swatch_cls = "hmap-swatch-boundary"
                                elif meta.layer_id == "facilities":
                                    swatch_cls = "hmap-swatch-circle"
                                elif meta.layer_id == "optimization":
                                    swatch_cls = "hmap-swatch-candidate"
                                swatch = ui.element("span").classes(swatch_cls)
                                if meta.layer_id != "boundary":
                                    swatch.style(f"background:{item.color};")
                                ui.label(item.label).classes("hmap-legend-label")

        def toggle_layer(layer_id: str, checked: bool) -> None:
            if bundle is None:
                return
            visible_layers[layer_id] = checked
            render_legend.refresh()
            if map_widget_ref:
                ui.run_javascript(build_layer_toggle_js(map_widget_ref[0], layer_id, checked))
            ui.notify(
                f"{bundle.layers[layer_id].label} {'shown' if checked else 'hidden'}",
                type="info",
                position="bottom-right",
                timeout=1200,
            )

        layout = ui.element("div").classes("hr-app")
        with layout:
            with ui.element("header").classes("app-topbar"):
                render_brand_lockup()
                render_global_search()
                with ui.element("div").classes("topbar-actions"):
                    if bundle is not None:
                        ui.label(bundle.classification_label).props(
                            f'aria-label="Data classification: {bundle.classification_label}"'
                        ).classes(
                            "hmap-badge "
                            + classification_badge_class(bundle.classification_kind)
                            + " topbar-classification"
                        )
                    if areas and selected_area is not None:
                        area_options = {
                            area.study_area_id: (
                                f"{area.administrative_region or area.country_name} "
                                f"({area.study_area_id})"
                            )
                            for area in areas
                        }
                        with ui.element("div").classes("topbar-area"):
                            ui.select(
                                options=area_options,
                                value=selected_area.study_area_id,
                                on_change=lambda event: (
                                    ui.navigate.to(
                                        _map_url(
                                            str(event.value),
                                            threshold
                                            or (
                                                bundle.selected_threshold_minutes
                                                if bundle is not None
                                                else None
                                            ),
                                            solution_id,
                                        )
                                    )
                                    if event.value
                                    and str(event.value) != selected_area.study_area_id
                                    else None
                                ),
                            ).props('dense outlined aria-label="Select study area"').classes(
                                "hmap-area-select"
                            )
                    render_user_menu(principal)

            with ui.element("div").classes("app-body"):
                render_map_rail(selected_area.study_area_id if selected_area else None)
                with (
                    ui.element("aside")
                    .props('id="layer-drawer" aria-label="Map layers"')
                    .classes("map-layer-drawer")
                ):
                    subtitle = ""
                    if selected_area is not None:
                        region = (
                            selected_area.administrative_region
                            or selected_area.country_name
                            or selected_area.study_area_id
                        )
                        subtitle = (
                            f'<span class="drawer-subtitle">{html.escape(region)} · '
                            f"{html.escape(selected_area.study_area_id)}</span>"
                        )
                    ui.html(
                        '<div><span class="drawer-eyebrow">Explore layers</span>'
                        '<h1 class="drawer-title">Health Intelligence Map</h1>'
                        + subtitle
                        + "</div>"
                        '<button type="button" class="icon-button" data-hr-panel="layers" '
                        'aria-label="Collapse map layers" aria-controls="layer-drawer" '
                        'aria-expanded="true"><span class="material-icons" '
                        'aria-hidden="true">close</span></button>',
                        sanitize=False,
                    ).classes("drawer-header")
                    with ui.element("div").classes("drawer-scroll"):
                        if requested_area_missing and selected_area is not None:
                            with ui.element("div").props('role="status"').classes("drawer-alert"):
                                ui.icon("info").props("aria-hidden=true")
                                ui.label(
                                    f"Study area '{study_area_id}' was not found; showing "
                                    f"'{selected_area.study_area_id}' instead."
                                )
                        if selected_area is None:
                            render_empty_state(
                                "No study areas available.",
                                "Configure a study area and catalog validated datasets before "
                                "opening the Health Intelligence Map.",
                            )
                        elif load_error is not None or bundle is None:
                            render_empty_state(
                                "Health Intelligence Map unavailable.",
                                load_error or "No map bundle could be built for this study area.",
                            )
                        else:
                            if bundle.classification_kind == "synthetic":
                                with ui.element("div").props('role="alert"').classes("drawer-alert"):
                                    ui.icon("science").props("aria-hidden=true")
                                    ui.label(
                                        "Synthetic demonstration data — fictional geometry and "
                                        "values for testing only. Not real healthcare evidence."
                                    )
                            elif bundle.classification_kind == "mixed":
                                with (
                                    ui.element("div")
                                    .props('role="alert"')
                                    .classes("drawer-alert drawer-alert-danger")
                                ):
                                    ui.icon("report_problem").props("aria-hidden=true")
                                    ui.label(
                                        "Mixed real and synthetic datasets detected in this study "
                                        "area. Verify individual source provenance before use."
                                    )
                            stale_names = [
                                meta.label
                                for meta in bundle.layers.values()
                                if meta.status == LayerStatus.STALE
                            ]
                            if stale_names:
                                with (
                                    ui.element("div")
                                    .props('role="status"')
                                    .classes("drawer-alert drawer-alert-info")
                                ):
                                    ui.icon("schedule").props("aria-hidden=true")
                                    ui.label(
                                        "Stale outputs are flagged and not displayed as current: "
                                        + "; ".join(stale_names)
                                        + "."
                                    )
                            if bundle.thresholds_minutes:
                                with ui.element("section").classes("hmap-panel"):
                                    ui.label("Travel-time threshold").classes("hmap-panel-heading")
                                    threshold_opts = {t: f"{t} minutes" for t in bundle.thresholds_minutes}
                                    ui.select(
                                        options=threshold_opts,
                                        value=bundle.selected_threshold_minutes,
                                        on_change=lambda event: ui.navigate.to(
                                            _map_url(
                                                bundle.study_area.study_area_id,
                                                int(cast(int, event.value)),
                                                bundle.selected_solution_id,
                                            )
                                        )
                                        if event.value
                                        and int(cast(int, event.value))
                                        != bundle.selected_threshold_minutes
                                        else None,
                                    ).props(
                                        'dense outlined aria-label="Select travel-time threshold"'
                                    ).classes("w-full")
                                    ui.label(
                                        "Refreshes screening from persisted cells without "
                                        "rerunning routing."
                                    ).classes("hmap-supporting-copy")
                            with ui.element("section").classes("hmap-panel"):
                                ui.label("Map layers").classes("hmap-panel-heading")
                                for layer_id in _LAYER_ORDER:
                                    meta = bundle.layers[layer_id]
                                    badge_text, badge_cls = layer_status_label(meta)
                                    with ui.element("div").classes("hmap-layer-row"):
                                        with ui.element("div").classes("hmap-layer-header"):
                                            checkbox = ui.checkbox(
                                                meta.label,
                                                value=visible_layers[layer_id],
                                                on_change=lambda event, lid=layer_id: toggle_layer(
                                                    lid, bool(event.value)
                                                ),
                                            ).props(
                                                f'aria-label="Toggle {meta.label}"'
                                                + ("" if meta.can_display else " disable")
                                            ).classes("hmap-layer-checkbox")
                                            if not meta.can_display:
                                                checkbox.disable()
                                            ui.label(badge_text).classes(f"hmap-badge {badge_cls}")
                                        details_parts: list[str] = []
                                        if meta.can_display:
                                            details_parts.append(f"{meta.feature_count:,} feature(s)")
                                        if meta.analysis_date:
                                            details_parts.append(
                                                meta.analysis_date.replace("T", " ").replace(
                                                    "+00:00", " UTC"
                                                )[:23]
                                            )
                                        if details_parts:
                                            ui.label(" · ".join(details_parts)).classes(
                                                "hmap-layer-meta"
                                            )
                                        if meta.note or meta.provenance:
                                            with ui.expansion("Layer details").props("dense").classes(
                                                "w-full hmap-layer-disclosure"
                                            ):
                                                if meta.note:
                                                    ui.label(meta.note).classes("hmap-layer-note")
                                                if meta.provenance:
                                                    ui.label(
                                                        f"Source: {meta.provenance}"
                                                    ).classes("hmap-layer-source")
                            if bundle.optimization_solutions:
                                _render_solution_selector(bundle)

                with ui.element("section").classes("map-stage"):
                    if bundle is not None and selected_area is not None:
                        region_name = bundle.study_area.administrative_region or bundle.study_area.country_name
                        threshold_text = bundle.selected_threshold_minutes or 30
                        ui.html(
                            '<span class="context-dot" aria-hidden="true"></span>'
                            f"<div><strong>{html.escape(region_name)} health intelligence</strong>"
                            f"<small>Modeled access threshold · {threshold_text} min</small></div>"
                            '<button type="button" class="map-context-open" '
                            'data-hr-panel="intelligence" aria-controls="context-panel" '
                            'aria-expanded="false">Open intelligence</button>',
                            sanitize=False,
                        ).classes("map-context-pill")
                        if not bundle.has_map_geometry or bundle.center is None:
                            with ui.element("div").classes("map-empty-overlay"):
                                render_empty_state(
                                    "No displayable map geometry.",
                                    "No valid boundary, facility, cell, or solution coordinates are "
                                    "available for this study area.",
                                )
                        else:
                            map_widget = ui.leaflet(center=bundle.center, zoom=8).classes(
                                "hmap-leaflet map-leaflet"
                            )
                            configure_basemap(map_widget)
                            ui.html(
                                '<span class="hr-map-loading-spinner" aria-hidden="true"></span>'
                                "<span>Loading background map…</span>",
                                sanitize=False,
                            ).props('role="status" aria-live="polite"').classes(
                                "hr-map-tile-loading"
                            )
                            ui.html(
                                '<span aria-hidden="true" class="material-icons">cloud_off</span>'
                                '<span><strong>Background map unavailable.</strong> '
                                'Study-area boundaries and available local overlays remain visible. '
                                'Healthcare data has not been inferred from missing map tiles.</span>',
                                sanitize=False,
                            ).props('role="status" aria-live="polite"').classes(
                                "hr-map-tile-state"
                            )
                            map_widget.run_map_method("scrollWheelZoom.disable")
                            map_widget_ref.append(map_widget.id)
                            init_js = build_leaflet_init_js(map_widget.id, bundle)
                            map_widget.on("init", lambda _: ui.run_javascript(init_js))
                        render_map_controls()
                        with (
                            ui.element("section")
                            .props('id="map-legend" role="region" aria-label="Map legend"')
                            .classes("map-legend-popup")
                        ):
                            render_legend()
                        with (
                            ui.element("aside")
                            .props(
                                'id="context-panel" role="dialog" aria-modal="false" '
                                'aria-label="Contextual health intelligence" '
                                'aria-hidden="true" inert'
                            )
                            .classes("context-panel")
                        ):
                            ui.html(
                                '<div class="context-heading">'
                                '<span class="context-eyebrow" id="context-eyebrow">Health intelligence · Area overview</span>'
                                f'<h2 class="context-title" id="context-title">{html.escape(region_name)}</h2>'
                                '<span class="context-subtitle" id="context-subtitle">'
                                f"{html.escape(bundle.study_area.country_name)} · {html.escape(bundle.classification_label)} · "
                                f"{html.escape(str(bundle.study_area.iso_country_code))}</span></div>"
                                '<button type="button" class="icon-button" data-context-close '
                                'aria-label="Close contextual panel"><span class="material-icons" '
                                'aria-hidden="true">close</span></button>',
                                sanitize=False,
                            ).classes("context-header")
                            with ui.element("div").classes("context-scroll"):
                                with ui.element("div").props('id="area-intel"'):
                                    _render_area_intelligence(bundle, threshold_text)
                                with ui.element("div").props('id="feature-intel" hidden'):
                                    _render_facility_template(bundle.study_area.study_area_id)
                    else:
                        render_map_controls()
                        with ui.element("div").classes("map-empty-overlay"):
                            render_empty_state(
                                "Map unavailable.",
                                load_error
                                or "Configure and validate a study area to explore healthcare intelligence.",
                            )
        config: dict[str, object] = {
            "classification": bundle.classification_label if bundle is not None else "Unavailable",
            "search": _search_items(
                cast(
                    tuple[object, ...],
                    tuple(
                        area
                        for area in areas
                        if can_access_study_area(
                            principal,
                            str(getattr(area, "study_area_id", "")),
                        )
                    ),
                ),
                selected_area,
                bundle,
                threshold or (bundle.selected_threshold_minutes if bundle else None),
            ),
            "facilities": _facility_payload(bundle),
        }
        ui.add_body_html(
            '<script type="application/json" id="hr-workspace-config">'
            + json_for_map(config)
            + "</script>"
        )
