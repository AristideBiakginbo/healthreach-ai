"""Unified NiceGUI Health Intelligence Map page (/map)."""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import cast
from urllib.parse import urlencode

from nicegui import ui

from app.config import get_settings
from app.data_engineering.catalog import list_catalog, list_study_areas
from app.domain.study_area import StudyArea
from app.ui.components import render_brand_lockup, render_empty_state, render_page_heading
from app.ui.copy import WORKSPACE_NAVIGATION_GROUPS
from app.ui.health_map_service import (
    COLOR_BOUNDARY,
    COLOR_CANDIDATE_SITE,
    LAYER_IDS,
    HealthMapBundle,
    LayerStatus,
    MapLayerMeta,
    load_health_map_bundle,
    map_layer_js_payload,
)
from app.ui.resource_planning_service import json_for_map
from app.ui.study_area_selection import select_default_study_area
from app.ui.theme import apply_theme

logger = logging.getLogger(__name__)

_STATUS_BADGE_META: dict[LayerStatus, tuple[str, str]] = {
    LayerStatus.AVAILABLE: ("Available", "hmap-badge-ok"),
    LayerStatus.STALE: ("Stale", "hmap-badge-warn"),
    LayerStatus.UNAVAILABLE: ("Unavailable", "hmap-badge-muted"),
    LayerStatus.INCOMPATIBLE: ("Incompatible", "hmap-badge-danger"),
}

_LAYER_ORDER: tuple[str, ...] = (
    "boundary",
    "population",
    "accessibility",
    "priority",
    "facilities",
    "optimization",
)


def _format_iso_date(value: str | None) -> str:
    if not value:
        return "Unavailable"
    return value.replace("T", " ").replace("+00:00", " UTC")[:23]


def _render_navigation(toggle_navigation: Callable[[], None]) -> None:
    with (
        ui.element("aside")
        .props('id="workspace-sidebar" aria-label="Workspace navigation"')
        .classes("workspace-sidebar")
    ):
        with ui.element("div").classes("workspace-sidebar-brand"):
            render_brand_lockup()
            ui.button(
                "Close",
                icon="close",
                on_click=toggle_navigation,
            ).props('aria-label="Close navigation" flat').classes("sidebar-close-button")
        with (
            ui.element("nav")
            .props('aria-label="Product sections"')
            .classes("workspace-sidebar-content")
        ):
            for group_name, items in WORKSPACE_NAVIGATION_GROUPS:
                with ui.element("div").classes("workspace-nav-group"):
                    if group_name:
                        ui.label(group_name).classes("workspace-nav-heading")
                    for label, icon, _ in items:
                        route = {
                            "Overview": "/workspace",
                            "Health Map": "/map",
                            "Accessibility": "/accessibility",
                            "Priority Areas": "/priority",
                            "Resource Planning": "/resource-planning",
                            "Data Explorer": "/data",
                        }.get(label)
                        if route is None:
                            with (
                                ui.element("div")
                                .props(
                                    f'role="link" aria-disabled="true" '
                                    f'aria-label="{label}, planned"'
                                )
                                .classes("workspace-nav-disabled")
                            ):
                                ui.icon(icon).classes("workspace-nav-icon").props(
                                    "aria-hidden=true"
                                )
                                ui.label(label).classes("workspace-nav-label")
                                ui.label("Planned").classes("workspace-nav-state")
                            continue

                        active = label == "Health Map"
                        display_label = (
                            "Priority Intelligence" if label == "Priority Areas" else label
                        )
                        with (
                            ui.link(target=route)
                            .props(
                                f'aria-label="{display_label}"'
                                + (' aria-current="page"' if active else "")
                            )
                            .classes(
                                "workspace-nav-link"
                                + (" workspace-nav-link-active" if active else "")
                            )
                        ):
                            ui.icon(icon).classes("workspace-nav-icon").props("aria-hidden=true")
                            ui.label(display_label).classes("workspace-nav-label")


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


def build_leaflet_init_js(
    map_element_id: int,
    bundle: HealthMapBundle,
) -> str:
    """Build safe JS that initializes ordered Leaflet layer groups for toggling."""

    payload_json = map_layer_js_payload(bundle)
    bounds_js = (
        json_for_map(
            {
                "south": bundle.bounds[0][0],
                "west": bundle.bounds[0][1],
                "north": bundle.bounds[1][0],
                "east": bundle.bounds[1][1],
            }
        )
        if bundle.bounds is not None
        else "null"
    )
    return (
        "(function() {"
        f" const el = getElement({map_element_id});"
        " if (!el || !el.map) return;"
        " const map = el.map;"
        " window.__hrMaps = window.__hrMaps || {};"
        f" const key = {map_element_id};"
        " if (window.__hrMaps[key]) {"
        "   Object.values(window.__hrMaps[key].layers).forEach(function(lyr) {"
        "     try { map.removeLayer(lyr); } catch (e) {}"
        "   });"
        " }"
        " function ensurePane(name, z) {"
        "   if (!map.getPane(name)) { const p = map.createPane(name); p.style.zIndex = String(z); }"
        " }"
        " ensurePane('hrBoundaryPane', 350);"
        " ensurePane('hrSurfacePane', 410);"
        " ensurePane('hrFacilitiesPane', 620);"
        " ensurePane('hrOptimizationPane', 650);"
        f" const payload = {payload_json};"
        " const layers = {};"
        " Object.entries(payload).forEach(function(entry) {"
        "   const id = entry[0];"
        "   const spec = entry[1];"
        "   let lyr = null;"
        "   if (id === 'boundary') {"
        "     lyr = L.geoJSON(spec.data, {"
        "       pane: 'hrBoundaryPane',"
        "       style: function() {"
        f"         return {{color: '{COLOR_BOUNDARY}', weight: 2.5,"
        f" fillColor: '{COLOR_BOUNDARY}', fillOpacity: 0.03}};"
        "       },"
        "       onEachFeature: function(f, l) {"
        "         if (f.properties && f.properties.tooltip)"
        "           l.bindTooltip(f.properties.tooltip, {sticky: true});"
        "       }"
        "     });"
        "   } else if (id === 'population' || id === 'accessibility' || id === 'priority') {"
        "     lyr = L.geoJSON(spec.data, {"
        "       pane: 'hrSurfacePane',"
        "       pointToLayer: function(f, latlng) {"
        "         const c = (f.properties && f.properties.color) || '#0F766E';"
        "         return L.circleMarker(latlng, {pane: 'hrSurfacePane', radius: 7,"
        "           color: '#FFFFFF', weight: 1, fillColor: c, fillOpacity: 0.8});"
        "       },"
        "       style: function(f) {"
        "         const c = (f.properties && f.properties.color) || '#94A3B8';"
        "         return {color: '#FFFFFF', weight: 0.45, fillColor: c, fillOpacity: 0.72};"
        "       },"
        "       onEachFeature: function(f, l) {"
        "         if (f.properties && f.properties.tooltip)"
        "           l.bindTooltip(f.properties.tooltip, {sticky: true});"
        "       }"
        "     });"
        "   } else if (id === 'facilities') {"
        "     lyr = L.geoJSON(spec.data, {"
        "       pane: 'hrFacilitiesPane',"
        "       pointToLayer: function(f, latlng) {"
        "         const c = (f.properties && f.properties.color) || '#2563EB';"
        "         return L.circleMarker(latlng, {pane: 'hrFacilitiesPane', radius: 5,"
        "           color: '#FFFFFF', weight: 1.5, fillColor: c, fillOpacity: 0.95});"
        "       },"
        "       onEachFeature: function(f, l) {"
        "         if (f.properties && f.properties.tooltip) l.bindTooltip(f.properties.tooltip);"
        "       }"
        "     });"
        "   } else if (id === 'optimization') {"
        "     lyr = L.geoJSON(spec.data, {"
        "       pane: 'hrOptimizationPane',"
        "       pointToLayer: function(f, latlng) {"
        f"         const c = (f.properties && f.properties.color) || '{COLOR_CANDIDATE_SITE}';"
        "         return L.circleMarker(latlng, {pane: 'hrOptimizationPane', radius: 9,"
        "           color: '#78350F', weight: 2.5, fillColor: c, fillOpacity: 0.9,"
        "           dashArray: '3 2'});"
        "       },"
        "       onEachFeature: function(f, l) {"
        "         if (f.properties && f.properties.tooltip) l.bindTooltip(f.properties.tooltip);"
        "       }"
        "     });"
        "   }"
        "   if (lyr) {"
        "     layers[id] = lyr;"
        "     if (spec.visible) lyr.addTo(map);"
        "   }"
        " });"
        " window.__hrMaps[key] = {map: map, layers: layers};"
        f" const b = {bounds_js};"
        " if (b) {"
        "   map.fitBounds([[b.south, b.west], [b.north, b.east]], {padding: [24, 24]});"
        " }"
        "})();"
    )


def build_layer_toggle_js(map_element_id: int, layer_id: str, visible: bool) -> str:
    """Return safe JS that toggles one named layer on an already-initialized Leaflet map."""

    safe_layer = json_for_map({"id": layer_id})
    visible_js = "true" if visible else "false"
    return (
        "(function() {"
        f" const state = window.__hrMaps && window.__hrMaps[{map_element_id}];"
        " if (!state || !state.map || !state.layers) return;"
        f" const id = ({safe_layer}).id;"
        " const lyr = state.layers[id];"
        " if (!lyr) return;"
        f" if ({visible_js}) {{"
        "   if (!state.map.hasLayer(lyr)) lyr.addTo(state.map);"
        " } else {"
        "   if (state.map.hasLayer(lyr)) state.map.removeLayer(lyr);"
        " }"
        "})();"
    )


def _classification_badge_class(kind: str) -> str:
    if kind == "real":
        return "hmap-badge-ok"
    if kind == "synthetic":
        return "hmap-badge-warn"
    if kind == "mixed":
        return "hmap-badge-danger"
    return "hmap-badge-muted"


def _layer_status_label(meta: MapLayerMeta) -> tuple[str, str]:
    if meta.status == LayerStatus.AVAILABLE and meta.is_historical:
        return "Historical", "hmap-badge-warn"
    return _STATUS_BADGE_META[meta.status]


def _select_study_area(
    areas: tuple[StudyArea, ...],
    requested_id: str | None,
) -> StudyArea | None:
    if not areas:
        return None
    if requested_id:
        match = next((area for area in areas if area.study_area_id == requested_id), None)
        if match is not None:
            return match
    records = tuple(list_catalog())
    selected = select_default_study_area(
        areas,
        records,
        get_settings().preferred_real_pilot_study_area_id,
    )
    if selected is not None:
        return selected
    return min(
        areas,
        key=lambda area: (area.study_area_id.casefold(), area.study_area_id),
    )


def register_health_map_page() -> None:
    """Register the unified /map Health Intelligence Map route."""

    @ui.page("/map")
    def health_map_page(
        study_area_id: str | None = None,
        threshold: int | None = None,
        solution_id: str | None = None,
    ) -> None:
        apply_theme()
        navigation_toggled = False
        layout = ui.element("div").classes("workspace-shell")

        def toggle_navigation() -> None:
            nonlocal navigation_toggled
            navigation_toggled = not navigation_toggled
            if navigation_toggled:
                layout.classes(add="navigation-toggled")
            else:
                layout.classes(remove="navigation-toggled")

        try:
            areas = tuple(list_study_areas())
        except Exception:
            logger.exception("Study-area registry could not be read for /map")
            areas = ()

        selected_area = _select_study_area(areas, study_area_id)
        requested_area_missing = bool(
            study_area_id and not any(a.study_area_id == study_area_id for a in areas)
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

        with layout:
            _render_navigation(toggle_navigation)

            with ui.element("div").classes("workspace-main"):
                with ui.element("header").classes("workspace-topbar hmap-topbar"):
                    with ui.element("div").classes("workspace-topbar-start"):
                        ui.button(
                            "Menu",
                            icon="menu",
                            on_click=toggle_navigation,
                        ).props('aria-controls="workspace-sidebar" flat').classes(
                            "workspace-topbar-button"
                        ).style("color: #334155 !important;")
                        ui.label("HealthReach").classes("mobile-brand")
                        with (
                            ui.element("nav")
                            .props('aria-label="Breadcrumb"')
                            .classes("breadcrumbs")
                        ):
                            ui.link("Workspace", "/workspace").classes("text-link")
                            ui.icon("chevron_right").props("aria-hidden=true")
                            ui.label("Health Map").classes("breadcrumb-current")
                    with ui.element("div").classes("workspace-topbar-end"):
                        if bundle is not None:
                            badge_cls = _classification_badge_class(bundle.classification_kind)
                            ui.label(bundle.classification_label).props(
                                f'aria-label="Data classification: {bundle.classification_label}"'
                            ).classes(f"hmap-badge {badge_cls}")
                        if areas and selected_area is not None:
                            area_options = {
                                area.study_area_id: (
                                    f"{area.administrative_region or area.country_name} "
                                    f"({area.study_area_id})"
                                )
                                for area in areas
                            }
                            ui.select(
                                options=area_options,
                                value=selected_area.study_area_id,
                                label="Study area",
                                on_change=lambda event: (
                                    ui.navigate.to(_map_url(str(event.value)))
                                    if event.value
                                    and str(event.value) != selected_area.study_area_id
                                    else None
                                ),
                            ).props('dense outlined aria-label="Select study area"').classes(
                                "hmap-area-select"
                            )

                with ui.element("main").classes("workspace-content hmap-content"):
                    render_page_heading(
                        "Health Intelligence Map",
                        (
                            "Unified view of persisted boundaries, modeled population, mapped "
                            "facilities, travel-time access, priority screening, and planning "
                            "sites."
                        ),
                    )

                    if requested_area_missing and selected_area is not None:
                        with ui.element("div").props('role="status"').classes("hmap-banner-warn"):
                            ui.icon("warning_amber").props("aria-hidden=true")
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
                        return

                    if load_error is not None or bundle is None:
                        render_empty_state(
                            "Health Intelligence Map unavailable.",
                            load_error or "No map bundle could be built for this study area.",
                        )
                        return

                    if bundle.classification_kind == "synthetic":
                        with ui.element("div").props('role="alert"').classes("hmap-banner-warn"):
                            ui.icon("science").props("aria-hidden=true")
                            ui.label(
                                "Synthetic demonstration data — fictional geometry and values "
                                "for testing only. Not real healthcare evidence."
                            )
                    elif bundle.classification_kind == "mixed":
                        with ui.element("div").props('role="alert"').classes("hmap-banner-danger"):
                            ui.icon("report_problem").props("aria-hidden=true")
                            ui.label(
                                "Mixed real and synthetic datasets detected in this study area. "
                                "Verify individual source provenance before use."
                            )

                    _render_kpi_strip(bundle)

                    visible_layers: dict[str, bool] = {
                        layer_id: bundle.layers[layer_id].default_visible
                        and bundle.layers[layer_id].can_display
                        for layer_id in LAYER_IDS
                    }

                    @ui.refreshable
                    def render_legend() -> None:
                        active = [
                            bundle.layers[lid]
                            for lid in _LAYER_ORDER
                            if visible_layers.get(lid, False) and bundle.layers[lid].can_display
                        ]
                        with ui.element("section").classes("hmap-panel"):
                            with ui.element("h2").classes("hmap-panel-heading"):
                                ui.label("Legend")
                            if not active:
                                ui.label("No layers are currently visible.").classes(
                                    "hmap-supporting-copy"
                                )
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
                                                ui.element("span").style(
                                                    f"background:{item.color};"
                                                    if meta.layer_id != "boundary"
                                                    else f"border-color:{item.color};"
                                                ).classes(swatch_cls)
                                                ui.label(item.label).classes(
                                                    "hmap-legend-label"
                                                )

                    with ui.element("div").classes("hmap-workspace"):
                        with (
                            ui.element("aside")
                            .props('aria-label="Map layers and controls"')
                            .classes("hmap-sidebar")
                        ):
                            if bundle.thresholds_minutes:
                                with ui.element("section").classes("hmap-panel"):
                                    with ui.element("h2").classes("hmap-panel-heading"):
                                        ui.label("Travel-time threshold")
                                    threshold_opts = {
                                        t: f"{t} minutes" for t in bundle.thresholds_minutes
                                    }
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
                                        "Updates Priority Areas screening and KPIs from "
                                        "persisted cell outputs without rerunning routing."
                                    ).classes("hmap-supporting-copy")

                            map_widget_ref: list[int] = []

                            def on_toggle(layer_id: str, checked: bool) -> None:
                                visible_layers[layer_id] = checked
                                render_legend.refresh()
                                if map_widget_ref:
                                    ui.run_javascript(
                                        build_layer_toggle_js(
                                            map_widget_ref[0],
                                            layer_id,
                                            checked,
                                        )
                                    )

                            with ui.element("section").classes("hmap-panel"):
                                with ui.element("h2").classes("hmap-panel-heading"):
                                    ui.label("Map layers")
                                for layer_id in LAYER_IDS:
                                    meta = bundle.layers[layer_id]
                                    badge_text, badge_cls = _layer_status_label(meta)
                                    with ui.element("div").classes("hmap-layer-row"):
                                        with ui.element("div").classes("hmap-layer-header"):
                                            checkbox = ui.checkbox(
                                                meta.label,
                                                value=visible_layers[layer_id],
                                                on_change=(
                                                    lambda event, lid=layer_id: on_toggle(
                                                        lid, bool(event.value)
                                                    )
                                                ),
                                            ).props(
                                                f'aria-label="Toggle {meta.label}"'
                                                + ("" if meta.can_display else " disable")
                                            ).classes("hmap-layer-checkbox")
                                            if not meta.can_display:
                                                checkbox.disable()
                                            ui.label(badge_text).classes(
                                                f"hmap-badge {badge_cls}"
                                            )
                                        details_parts: list[str] = []
                                        if meta.can_display:
                                            details_parts.append(
                                                f"{meta.feature_count:,} feature(s)"
                                            )
                                        if meta.analysis_date:
                                            details_parts.append(
                                                _format_iso_date(meta.analysis_date)
                                            )
                                        if details_parts:
                                            ui.label(" · ".join(details_parts)).classes(
                                                "hmap-layer-meta"
                                            )
                                        if meta.note:
                                            ui.label(meta.note).classes("hmap-layer-note")

                            if bundle.optimization_solutions:
                                _render_solution_selector(bundle)

                            render_legend()

                        with ui.element("section").classes("hmap-map-column"):
                            with ui.element("div").classes("hmap-map-card"):
                                if not bundle.has_map_geometry or bundle.center is None:
                                    render_empty_state(
                                        "No displayable map geometry.",
                                        "No valid boundary, facility, cell, or solution "
                                        "coordinates are available for this study area.",
                                    )
                                else:
                                    map_widget = ui.leaflet(
                                        center=bundle.center,
                                        zoom=8,
                                    ).classes("hmap-leaflet")
                                    map_widget.run_map_method("scrollWheelZoom.disable")
                                    map_widget_ref.append(map_widget.id)
                                    init_js = build_leaflet_init_js(map_widget.id, bundle)
                                    map_widget.on(
                                        "init",
                                        lambda _: ui.run_javascript(init_js),
                                    )

                            _render_provenance_and_limitations(bundle)


def _render_kpi_strip(bundle: HealthMapBundle) -> None:
    pop_value = (
        f"{bundle.modeled_population_total:,.0f}"
        if bundle.modeled_population_total is not None
        else "Unavailable"
    )
    pop_note = (
        f"Modeled estimate ({bundle.population_reference_year})"
        if bundle.population_reference_year
        else "Modeled estimate, not census"
    )
    fac_total = sum(bundle.facility_type_counts.values())
    fac_value = f"{fac_total:,}" if fac_total > 0 else "Unavailable"
    fac_note = (
        ", ".join(f"{k}: {v}" for k, v in sorted(bundle.facility_type_counts.items()))
        if bundle.facility_type_counts
        else "No mapped coordinates"
    )
    if (
        bundle.priority_status == LayerStatus.AVAILABLE
        and bundle.priority_coverage_percent is not None
    ):
        acc_value = f"{bundle.priority_coverage_percent:.1f}%"
        acc_note = (
            f"Modeled within {bundle.selected_threshold_minutes} min "
            f"({bundle.accessibility_analysis_id[:8] if bundle.accessibility_analysis_id else ''})"
        )
    elif bundle.accessibility_status == LayerStatus.STALE:
        acc_value = "Stale"
        acc_note = "Source data or config changed"
    else:
        acc_value = "Unavailable"
        acc_note = "No current accessibility output"

    if (
        bundle.priority_status == LayerStatus.AVAILABLE
        and bundle.priority_score_percent is not None
    ):
        pri_value = f"{bundle.priority_score_percent:.1f}%"
        pri_note = "Not demonstrated within threshold"
    elif bundle.priority_status == LayerStatus.STALE:
        pri_value = "Stale"
        pri_note = "Out of date with current sources"
    else:
        pri_value = "Unavailable"
        pri_note = "Requires current cell outputs"

    cards = (
        ("Modeled population", pop_value, pop_note),
        ("Mapped facilities", fac_value, fac_note),
        ("Modeled coverage", acc_value, acc_note),
        ("Priority screen", pri_value, pri_note),
    )
    with ui.element("section").props('aria-label="Study-area summary"').classes("hmap-kpis"):
        for title, value, note in cards:
            with ui.element("div").classes("hmap-kpi-card"):
                ui.label(title).classes("hmap-kpi-label")
                ui.label(value).classes("hmap-kpi-value")
                ui.label(note).classes("hmap-kpi-note")


def _render_solution_selector(bundle: HealthMapBundle) -> None:
    compatible = [s for s in bundle.optimization_solutions if s.compatible]
    with ui.element("section").classes("hmap-panel"):
        with ui.element("h2").classes("hmap-panel-heading"):
            ui.label("Resource Planning solution")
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
    with ui.element("div").classes("hmap-detail-grid"):
        with ui.element("section").classes("hmap-panel"):
            with ui.element("h2").classes("hmap-panel-heading"):
                ui.label("Provenance and analysis status")
            for label, value in bundle.provenance_items:
                with ui.element("div").classes("hmap-prov-row"):
                    ui.label(label).classes("hmap-prov-label")
                    ui.label(value).classes("hmap-prov-value")
        with ui.element("section").classes("hmap-panel"):
            with ui.element("h2").classes("hmap-panel-heading"):
                ui.label("Data rules and limitations")
            for item in bundle.limitations:
                with ui.element("p").classes("hmap-limitation-item"):
                    ui.label(item)
