# ruff: noqa: E501
"""Persistent map-centric workspace at ``/map``.

The Leaflet map is constructed once and never lives inside a refreshable panel.
Tools are lazily rendered beside it, feature details open in a bottom drawer,
and a per-request ``WorkspaceState`` plus ``MapOverlayManager`` tracks state.
Existing analytical services, authorization checks, and API contracts are reused.
"""

from __future__ import annotations

import asyncio
import html
import json
import logging
import re
from typing import Any, Literal, cast
from urllib.parse import parse_qs, urlencode, urlparse

from nicegui import ui
from nicegui.events import GenericEventArguments, UploadEventArguments

from app.agent.orchestrator import run_agent_turn
from app.agent.schemas import AgentChatRequest, AgentChatResponse, AgentIntent
from app.auth.models import Principal, Role
from app.auth.store import (
    can_access_study_area,
    create_agent_session,
    create_organization_user,
    list_organization_users,
    reset_agent_session,
)
from app.data_engineering.catalog import list_catalog
from app.data_engineering.local_import import LocalImportError, import_uploaded_dataset
from app.data_engineering.schemas import DataClassification
from app.health_burden.catalog import WHO_TB_INCIDENCE_INDICATOR_ID
from app.health_burden.schemas import (
    GeographicContextLevel,
    HealthBurdenContextResponse,
    ServiceAvailability,
)
from app.health_burden.service import analyze_health_burden_trend, get_health_burden_context
from app.priority.engine import analyze_priority_sensitivity, compute_health_priority
from app.priority.schemas import HealthPriorityRequest, HealthPriorityResult, PriorityWeights
from app.ui import health_map as health_map_ui
from app.ui.accessibility_view import render_accessibility_context
from app.ui.components import render_brand_lockup, render_empty_state
from app.ui.health_map import (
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
from app.ui.map_workspace import (
    _facility_payload,
    _render_health_burden_context_card,
    _render_health_priority_card,
    _render_kpi_strip,
    _render_priority_section,
    _render_provenance_and_limitations,
    _search_items,
)
from app.ui.resource_planning_service import (
    ResourcePlanningApiError,
    compatible_baselines,
    compatible_candidate_sets,
    compatible_routing_relations,
    get_optimization_inputs,
    json_for_map,
    make_scenario_request,
    solve_scenario,
    validate_scenario,
)
from app.ui.shell import render_global_search, render_map_controls, render_user_menu
from app.ui.theme import apply_theme
from app.ui.workspace_state import (
    ADMIN_ROLES,
    TOOL_BY_ID,
    MapOverlayManager,
    WorkspaceState,
    allowed_tool_ids,
    allowed_tools,
)

logger = logging.getLogger(__name__)

_LAYER_ORDER: tuple[str, ...] = (
    "boundary",
    "population",
    "accessibility",
    "priority",
    "facilities",
    "optimization",
)
_ROLE_LABELS = {
    Role.PLATFORM_ADMIN: "Platform administrator",
    Role.ORGANIZATION_ADMIN: "Organization administrator",
    Role.HEALTH_ANALYST: "Health analyst",
    Role.VIEWER: "Viewer",
}
_CLASSIFICATION_BADGES = {
    "observed": ("Observed", "hmap-badge-ok"),
    "estimated": ("Survey estimate", "hmap-badge-warn"),
    "modeled": ("Modeled estimate", "hmap-badge-info"),
    "derived": ("Derived", "hmap-badge-muted"),
    "synthetic": ("Synthetic", "hmap-badge-danger"),
}
_AI_TOOL_BY_INTENT: dict[AgentIntent, str] = {
    AgentIntent.PRIORITY_ASSESSMENT: "priority",
    AgentIntent.WEIGHT_SCENARIO: "priority",
    AgentIntent.ACCESSIBILITY_GAPS: "accessibility",
    AgentIntent.HEALTH_BURDEN_LOCAL: "burden",
    AgentIntent.HEALTH_BURDEN_REGIONAL: "burden",
    AgentIntent.HEALTH_BURDEN_COUNTRY: "burden",
    AgentIntent.INDICATORS_LIST: "burden",
    AgentIntent.DATA_GAPS: "burden",
    AgentIntent.TREND_ANALYSIS: "burden",
    AgentIntent.RESOURCE_PLANNING: "planning",
}
_AI_AUTO_OVERLAYS: dict[AgentIntent, str] = {
    AgentIntent.PRIORITY_ASSESSMENT: "priority",
    AgentIntent.ACCESSIBILITY_GAPS: "accessibility",
}


def _map_url(
    area_id: str,
    threshold: int | None = None,
    solution_id: str | None = None,
    tool: str | None = None,
) -> str:
    params: dict[str, str] = {"study_area_id": area_id}
    if threshold is not None:
        params["threshold"] = str(threshold)
    if solution_id is not None:
        params["solution_id"] = solution_id
    if tool and tool != "explore":
        params["tool"] = tool
    return f"/map?{urlencode(params)}"


def _format_value(value: float | None) -> str:
    if value is None:
        return "Not reported"
    if float(value).is_integer():
        return f"{int(value):,}"
    return f"{value:,.2f}"


def _strip_tooltip(value: object) -> str:
    text = re.sub(r"<[^>]+>", " · ", str(value or ""))
    return re.sub(r"\s+", " ", html.unescape(text)).strip(" ·")


def _tool_search_items(base: list[dict[str, object]], active_tool: str) -> list[dict[str, object]]:
    """Route analysis/indicator searches into workspace tools rather than pages."""
    tool_for_label = {
        "Health Priority assessment": "priority",
        "Health burden context": "burden",
        "Population accessibility screen": "accessibility",
        "Resource Planning scenarios": "planning",
        "AI Assistant": "ai",
    }
    result: list[dict[str, object]] = []
    for raw in base:
        item = dict(raw)
        kind = item.get("kind")
        if kind == "Analysis":
            tool = tool_for_label.get(str(item.get("label", "")))
            if tool:
                item["action"] = "tool"
                item["tool"] = tool
                item["meta"] = f"Opens inside the map workspace · {item.get('meta', '')}"
                item.pop("url", None)
        elif kind == "Indicator":
            condition_id = parse_qs(urlparse(str(item.get("url", ""))).query).get("condition_id", [None])[0]
            item["action"] = "indicator"
            item["tool"] = "burden"
            if condition_id:
                item["conditionId"] = condition_id
            item["meta"] = f"Opens Health Burden · {item.get('meta', '')}"
            item.pop("url", None)
        elif kind in ("Study area", "Country") and isinstance(item.get("url"), str):
            url = str(item["url"])
            if active_tool != "explore":
                url += ("&" if "?" in url else "?") + urlencode({"tool": active_tool})
            item["url"] = url
        result.append(item)
    return result


def register_map_center_page() -> None:
    """Register the map-centric authenticated workspace on ``/map``."""

    @ui.page("/map")
    def map_center_page(
        study_area_id: str | None = None,
        threshold: int | None = None,
        solution_id: str | None = None,
        tool: str | None = None,
    ) -> None:
        apply_theme()
        workspace_client = ui.context.client
        raw_principal = getattr(ui.context.client.request.state, "principal", None)
        principal = raw_principal if isinstance(raw_principal, Principal) else None
        if principal is None:
            ui.navigate.to("/login")
            return
        allowed = allowed_tools(principal)
        allowed_ids = allowed_tool_ids(principal)
        try:
            registered_areas = tuple(health_map_ui.list_study_areas())
        except Exception:
            logger.exception("Study-area registry could not be read for /map")
            registered_areas = ()
        areas = tuple(
            area
            for area in registered_areas
            if can_access_study_area(principal, str(getattr(area, "study_area_id", "")))
        )
        selected_area = health_map_ui.select_study_area(
            areas,
            study_area_id,
            health_map_ui.get_settings().preferred_real_pilot_study_area_id,
        )
        requested_area_missing = bool(
            study_area_id and not any(area.study_area_id == study_area_id for area in areas)
        )
        selected_id = selected_area.study_area_id if selected_area is not None else None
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
                logger.exception("Could not assemble map workspace for %s", selected_id)
                load_error = "Map data could not be loaded. Inspect Data and sources or Technical status."
        state = WorkspaceState()
        state.select_study_area(selected_id)
        overlays = MapOverlayManager(state)
        if bundle is not None:
            default_visible = {
                layer_id: bundle.layers[layer_id].default_visible and bundle.layers[layer_id].can_display
                for layer_id in LAYER_IDS
            }
            state.initialize_layers(default_visible)
            if bundle.center is not None:
                state.map_center = (float(bundle.center[0]), float(bundle.center[1]))
            if bundle.bounds is not None:
                state.update_map_view(
                    bounds={
                        "south": bundle.bounds[0][0],
                        "west": bundle.bounds[0][1],
                        "north": bundle.bounds[1][0],
                        "east": bundle.bounds[1][1],
                    }
                )
        initial_tool = tool if tool in allowed_ids else "explore"
        state.open_tool(initial_tool)
        threshold_minutes = bundle.selected_threshold_minutes if bundle and bundle.selected_threshold_minutes else (threshold or 30)
        region_name: str = str(
            (bundle.study_area.administrative_region or bundle.study_area.country_name)
            if bundle is not None
            else (
                (selected_area.administrative_region or selected_area.country_name)
                if selected_area is not None
                else "Study area"
            )
        )

        # Session/page-local caches. None of these are module globals.
        ai_session_id: str | None = None
        ai_history: list[dict[str, Any]] = []
        ai_loading = False
        ai_error: str | None = None
        burden_cache: dict[str, Any] = {"loaded": False, "context": None, "error": None}
        priority_cache: dict[tuple[Any, ...], HealthPriorityResult] = {}
        sensitivity_cache: dict[tuple[Any, ...], Any] = {}
        planning: dict[str, Any] = {
            "started": False,
            "loading": False,
            "loaded": False,
            "error": None,
            "inputs": None,
            "baseline_id": None,
            "candidate_id": None,
            "route_id": None,
            "p": 1.0,
            "threshold": 0.0,
            "running": False,
            "message": "",
            "validated": None,
            "solution": None,
        }
        import_state: dict[str, Any] = {"busy": False}
        rail_buttons: dict[str, Any] = {}
        facilities_by_index: dict[int, dict[str, Any]] = {}
        if bundle is not None:
            for facility in _facility_payload(bundle):
                facilities_by_index[int(cast(int, facility["index"]))] = facility

        root_classes = "hr-app map-center"
        if state.panel_open:
            root_classes += " ws-panel-open"
        root = ui.element("main").props(
            f'role="main" aria-label="HealthReach AI Health Intelligence Map workspace" '
            f'data-active-tool="{state.active_tool}" data-study-area="{html.escape(selected_id or "")}"'
        ).classes(root_classes)

        def js(script: str) -> Any:
            return workspace_client.run_javascript(script)

        def notify(
            message: str,
            *,
            type: Literal["positive", "negative", "warning", "info", "ongoing"] = "info",
            **kwargs: Any,
        ) -> Any:
            with root:
                return ui.notify(message, type=type, **kwargs)

        def set_layer_visibility(layer_id: str, visible: bool, *, refresh_legend: bool = True) -> None:
            if bundle is None or layer_id not in bundle.layers or not bundle.layers[layer_id].can_display:
                return
            state.set_layer_visibility(layer_id, visible)
            js(f"window.HRWorkspace && HRWorkspace.setLayerVisible({json.dumps(layer_id)}, {'true' if visible else 'false'});")
            if refresh_legend:
                render_legend.refresh()

        def toggle_layer_action(layer_id: str) -> None:
            if bundle is None or layer_id not in bundle.layers:
                return
            new_value = not state.active_layers.get(layer_id, False)
            set_layer_visibility(layer_id, new_value)
            notify(f"{bundle.layers[layer_id].label} {'shown' if new_value else 'hidden'}", position="bottom-right", timeout=1200)
            render_panel.refresh()

        def set_layer_opacity(layer_id: str, opacity: float) -> None:
            value = state.set_layer_opacity(layer_id, opacity)
            js(f"window.HRWorkspace && HRWorkspace.setLayerOpacity({json.dumps(layer_id)}, {value:.3f});")

        def set_basemap_opacity(opacity: float) -> None:
            value = state.set_layer_opacity("basemap", opacity)
            state.basemap_opacity = value
            js(f"window.HRWorkspace && HRWorkspace.setLayerOpacity('basemap', {value:.3f});")

        def remove_temporary_overlay(overlay_id: str) -> None:
            overlays.remove_temporary(overlay_id)
            js(f"window.HRWorkspace && HRWorkspace.removeOverlay({json.dumps(overlay_id)});")
            render_legend.refresh()
            render_panel.refresh()

        def set_temporary_overlay_visibility(overlay_id: str, visible: bool) -> None:
            overlay = state.map_overlays.get(overlay_id)
            if overlay is None:
                return
            overlay["active"] = visible
            js(f"window.HRWorkspace && HRWorkspace.setOverlayVisible({json.dumps(overlay_id)}, {'true' if visible else 'false'});")
            render_legend.refresh()

        def set_temporary_overlay_opacity(overlay_id: str, opacity: float) -> None:
            overlays.set_opacity(overlay_id, opacity)
            js(f"window.HRWorkspace && HRWorkspace.setOverlayOpacity({json.dumps(overlay_id)}, {max(0.0, min(1.0, opacity)):.3f});")

        @ui.refreshable
        def render_legend() -> None:
            with ui.element("div").classes("legend-heading"):
                ui.label("Legend")
            if bundle is None:
                return
            active = [
                bundle.layers[lid]
                for lid in _LAYER_ORDER
                if state.active_layers.get(lid, False) and bundle.layers[lid].can_display
            ]
            if not active and not overlays.active_temporary_ids():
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
            for overlay in state.map_overlays.values():
                if not overlay.get("active"):
                    continue
                with ui.element("div").classes("hmap-legend-group"):
                    ui.label(str(overlay["label"])).classes("hmap-legend-title")
                    with ui.element("div").classes("hmap-legend-items"):
                        for overlay_item in cast(list[dict[str, str]], overlay.get("legend", [])):
                            with ui.element("div").classes("hmap-legend-item"):
                                swatch = ui.element("span").classes("hmap-swatch hmap-swatch-candidate")
                                swatch.style(f"background:{overlay_item.get('color', '#D97706')};")
                                ui.label(overlay_item.get("label", "Temporary result")).classes("hmap-legend-label")

        def render_layers_panel() -> None:
            if bundle is None:
                ui.label("No validated map layers are available for this study area.").classes("ws-muted")
                return
            with ui.element("div").classes("ws-card"):
                ui.label("Basemap · OpenStreetMap").classes("ws-section-title")
                ui.label("Canonical HTTPS tiles with attribution. Map data remains separate from local health layers.").classes("ws-muted")
                with ui.element("div").classes("ws-opacity-row").style("margin-left:0;margin-top:9px;"):
                    ui.icon("opacity").props("aria-hidden=true")
                    ui.slider(
                        min=0,
                        max=100,
                        value=int(state.layer_opacity.get("basemap", 1.0) * 100),
                        on_change=lambda e: set_basemap_opacity(float(e.value) / 100.0),
                    ).props('dense aria-label="Basemap opacity"').classes("w-full")
            with ui.element("div").classes("ws-card"):
                ui.label("Map layers").classes("ws-section-title")
                ui.label("Visibility and opacity update the mounted map immediately.").classes("ws-muted")
                for layer_id in _LAYER_ORDER:
                    meta = bundle.layers[layer_id]
                    badge_text, badge_cls = layer_status_label(meta)
                    with ui.element("div").classes("ws-layer-row"):
                        with ui.element("div").classes("ws-layer-head"):
                            checkbox = ui.checkbox(
                                meta.label,
                                value=state.active_layers.get(layer_id, False),
                                on_change=lambda e, lid=layer_id: set_layer_visibility(lid, bool(e.value)),
                            ).props(f'aria-label="Toggle {meta.label}"' + ("" if meta.can_display else " disable"))
                            if not meta.can_display:
                                checkbox.disable()
                            ui.label(badge_text).classes(f"hmap-badge {badge_cls}")
                        details_parts: list[str] = []
                        if meta.can_display:
                            details_parts.append(f"{meta.feature_count:,} feature(s)")
                        if meta.analysis_date:
                            details_parts.append(meta.analysis_date.replace("T", " ").replace("+00:00", " UTC")[:23])
                        if details_parts:
                            ui.label(" · ".join(details_parts)).classes("ws-layer-meta")
                        if meta.can_display:
                            opacity_pct = int(state.layer_opacity.get(layer_id, 1.0) * 100)
                            with ui.element("div").classes("ws-opacity-row"):
                                ui.icon("opacity", size="15px").props("aria-hidden=true")
                                opacity_slider = ui.slider(
                                    min=20,
                                    max=100,
                                    step=5,
                                    value=opacity_pct,
                                    on_change=lambda e, lid=layer_id: set_layer_opacity(lid, float(e.value) / 100.0),
                                ).props(f'dense aria-label="Opacity for {meta.label}"').classes("w-full")
                                opacity_label = ui.label(f"{opacity_pct}%").classes("ws-opacity-value")
                                opacity_label.bind_text_from(opacity_slider, "value", backward=lambda value: f"{int(value)}%")
                        if meta.note or meta.provenance:
                            with ui.expansion("Layer details").props("dense").classes("w-full ws-layer-details"):
                                if meta.note:
                                    ui.label(meta.note).classes("hmap-layer-note style")
                                if meta.provenance:
                                    ui.label(f"Source: {meta.provenance}").classes("hmap-layer-source")
                ui.label("Visible legends").classes("ws-section-title").style("margin-top:8px")
                for meta in [bundle.layers[lid] for lid in _LAYER_ORDER if state.active_layers.get(lid, False) and bundle.layers[lid].can_display]:
                    ui.label(meta.label).classes("ws-muted").style("font-weight:650;margin-top:4px")
                    with ui.element("div").classes("hmap-legend-items"):
                        for item in meta.legend_bins:
                            with ui.element("div").classes("hmap-legend-item"):
                                swatch = ui.element("span").classes("hmap-swatch")
                                swatch.style(f"background:{item.color};")
                                ui.label(item.label).classes("hmap-legend-label")
            if state.map_overlays:
                with ui.element("div").classes("ws-card ws-card-warn"):
                    ui.label("Temporary analysis overlays").classes("ws-section-title")
                    ui.label("These results are not saved source layers. They remain visible while switching tools and are cleared on reload or study-area change.").classes("ws-muted")
                    for overlay_id, overlay in list(state.map_overlays.items()):
                        with ui.element("div").classes("ws-layer-row"):
                            with ui.element("div").classes("ws-layer-head"):
                                ui.checkbox(
                                    str(overlay.get("label", overlay_id)),
                                    value=bool(overlay.get("active", True)),
                                    on_change=lambda e, oid=overlay_id: set_temporary_overlay_visibility(oid, bool(e.value)),
                                )
                                ui.label("Temporary").classes("ws-overlay-chip")
                            with ui.element("div").classes("ws-opacity-row"):
                                ui.icon("opacity", size="15px").props("aria-hidden=true")
                                overlay_slider = ui.slider(
                                    min=20,
                                    max=100,
                                    step=5,
                                    value=int(state.layer_opacity.get(overlay_id, 1.0) * 100),
                                    on_change=lambda e, oid=overlay_id: set_temporary_overlay_opacity(oid, float(e.value) / 100.0),
                                ).props("dense aria-label=\"Temporary overlay opacity\"").classes("w-full")
                                overlay_label = ui.label(f"{int(state.layer_opacity.get(overlay_id, 1.0) * 100)}%").classes("ws-opacity-value")
                                overlay_label.bind_text_from(overlay_slider, "value", backward=lambda value: f"{int(value)}%")
                            if overlay.get("provenance"):
                                ui.label(str(overlay["provenance"])).classes("ws-layer-meta style")

        # ---- Shared lazy caches -------------------------------------------------------
        def get_burden_context() -> HealthBurdenContextResponse | None:
            if burden_cache["loaded"]:
                return cast(HealthBurdenContextResponse | None, burden_cache["context"])
            burden_cache["loaded"] = True
            if selected_id is None:
                return None
            try:
                context = get_health_burden_context(study_area_id=selected_id)
                burden_cache["context"] = context
                return context
            except Exception:
                burden_cache["error"] = "Health burden snapshots could not be loaded."
                logger.warning("Burden panel unavailable", exc_info=True)
                return None

        def render_burden_panel() -> None:
            context = get_burden_context()
            if context is None:
                ui.label(str(burden_cache.get("error") or "No burden context is available.")).classes("ws-card ws-card-error")
                return
            level = str(state.active_filters.get("burden_level", GeographicContextLevel.STUDY_AREA.value))
            classification = str(state.active_filters.get("burden_classification", "all"))
            condition = str(state.active_filters.get("burden_condition", "all"))
            observations_by_level = {
                GeographicContextLevel.STUDY_AREA.value: context.study_area_observations,
                GeographicContextLevel.PARENT_REGION.value: context.parent_region_observations,
                GeographicContextLevel.COUNTRY.value: context.country_observations,
            }
            observations = observations_by_level.get(level, context.study_area_observations)

            def change_filter(key: str, value: object) -> None:
                state.active_filters[key] = value
                if key == "burden_level":
                    state.active_filters["burden_condition"] = "all"
                render_panel.refresh()

            with ui.element("div").classes("ws-card"):
                ui.label("Geographic context").classes("ws-section-title")
                with ui.element("div").classes("ws-form-grid").style("margin-top:8px"):
                    ui.select(
                        options={
                            "study_area": "Study Area",
                            "parent_region": "Parent Region",
                            "country": "Country Context",
                        },
                        value=level,
                        label="Level",
                        on_change=lambda e: change_filter("burden_level", str(e.value)),
                    ).props("dense outlined")
                    ui.select(
                        options={"all": "All classifications", "observed": "Observed", "estimated": "Survey estimate", "modeled": "Modeled estimate"},
                        value=classification,
                        label="Classification",
                        on_change=lambda e: change_filter("burden_classification", str(e.value)),
                    ).props("dense outlined")
            conditions = {"all": "All conditions"}
            conditions.update({obs.condition_id: obs.condition_id.replace("_", " ").title() for obs in observations})
            if condition not in conditions:
                condition = "all"
            ui.select(conditions, value=condition, label="Condition / indicator", on_change=lambda e: change_filter("burden_condition", str(e.value))).props("dense outlined").classes("w-full")
            filtered = [
                obs
                for obs in observations
                if (classification == "all" or obs.statistic_classification.value == classification)
                and (condition == "all" or obs.condition_id == condition)
            ]
            source_count = len(context.source_provenance)
            scope_label = context.study_area_region or context.parent_region_name or selected_area.country_name if selected_area else region_name
            with ui.element("div").classes("ws-kpi-grid"):
                for label, value, note in (
                    ("Observations", str(len(filtered)), f"of {len(observations)} at this level"),
                    ("Verified sources", str(source_count), "Catalogued and checksummed"),
                    ("Geographic level", level.replace("_", " ").title(), "Never silently downscaled"),
                    ("Scope", str(scope_label or region_name), "Reported geography"),
                ):
                    with ui.element("div").classes("ws-kpi"):
                        ui.label(label).classes("ws-kpi-label")
                        ui.label(value).classes("ws-kpi-value")
                        ui.label(note).classes("ws-kpi-note")
            if level == "country" and selected_area is not None:
                try:
                    trend = analyze_health_burden_trend(country_iso2=selected_area.iso_country_code, indicator_id=WHO_TB_INCIDENCE_INDICATOR_ID)
                except Exception:
                    trend = None
                if trend is not None and trend.status == ServiceAvailability.AVAILABLE and trend.points:
                    ui.label("Validated temporal trend · WHO TB incidence").classes("ws-section-title")
                    chart_option: dict[str, Any] = {
                        "animation": False,
                        "grid": {"left": 38, "right": 12, "top": 14, "bottom": 36},
                        "tooltip": {
                            "trigger": "axis",
                            "backgroundColor": "#0B2545",
                            "borderWidth": 0,
                            "textStyle": {"color": "#F2FAFF", "fontSize": 11},
                        },
                        "xAxis": {
                            "type": "category",
                            "boundaryGap": False,
                            "data": [point.period_label for point in trend.points],
                            "axisLabel": {"interval": 4, "fontSize": 9, "color": "#71899D"},
                            "axisLine": {"lineStyle": {"color": "#C9DBE6"}},
                            "axisTick": {"show": False},
                        },
                        "yAxis": {
                            "type": "value",
                            "scale": True,
                            "splitNumber": 3,
                            "axisLabel": {"fontSize": 9, "color": "#71899D"},
                            "splitLine": {"lineStyle": {"color": "#E8F0F5"}},
                        },
                        "series": [
                            {
                                "name": trend.indicator_name,
                                "type": "line",
                                "data": [[point.period_label, point.value] for point in trend.points],
                                "symbol": "circle",
                                "symbolSize": 5,
                                "showSymbol": False,
                                "lineStyle": {"color": "#0F766E", "width": 2.2},
                                "itemStyle": {"color": "#0F766E"},
                                "areaStyle": {"color": "rgba(15, 118, 110, 0.10)"},
                            }
                        ],
                    }
                    with ui.element("div").props(
                        'role="img" aria-label="Validated country TB incidence temporal trend in cases per 100 000 population per year"'
                    ).classes("w-full").style("width:100%;min-width:0"):
                        ui.echart(chart_option).classes("w-full").style("height:185px;width:100%")
                    first_point, last_point = trend.points[0], trend.points[-1]
                    ui.label(
                        f"{first_point.period_label}: {first_point.value:.1f} → {last_point.period_label}: {last_point.value:.1f} · {trend.unit}. "
                        "Annual source values; hover or tap the line for exact values."
                    ).classes("ws-muted")
            if filtered:
                for obs in filtered[:12]:
                    badge_label, badge_cls = _CLASSIFICATION_BADGES.get(obs.statistic_classification.value, ("Classified", "hmap-badge-muted"))
                    with ui.element("article").classes("ws-card"):
                        with ui.element("div").style("display:flex;align-items:flex-start;justify-content:space-between;gap:8px"):
                            ui.label(obs.condition_id.replace("_", " ").title()).classes("ws-section-title")
                            ui.label(badge_label).classes(f"hmap-badge {badge_cls}")
                        ui.label(f"{obs.geographic_unit.name} · {obs.period.label} · {obs.geographic_unit.source_geography_level}").classes("ws-muted")
                        with ui.element("div").classes("ws-card-metric-row").style("display:flex;align-items:baseline;gap:6px;margin-top:7px"):
                            ui.label(_format_value(obs.value)).classes("ws-kpi-value").style("margin-top:0")
                            ui.label(obs.unit).classes("ws-muted")
                        if obs.limitations:
                            with ui.expansion("Source note").props("dense").classes("w-full ws-layer-details").style("margin-left:0 !important"):
                                for note in obs.limitations[:3]:
                                    ui.label(f"• {note}").classes("ws-muted")
            else:
                with ui.element("div").classes("ws-card ws-q-empty"):
                    ui.label("No observations match these filters at the selected level.")
            with ui.element("div").classes("ws-card"):
                ui.label("Map integration").classes("ws-section-title")
                ui.label("Health burden is reported at study-area, regional, or national level. These values are not disaggregated into subarea polygons, so no artificial local overlay is drawn.").classes("ws-muted")
                with ui.element("div").classes("ws-actions").style("margin-top:9px"):
                    ui.button("Show study-area boundary", icon="crop_free", on_click=lambda: set_layer_visibility("boundary", True)).props("flat no-caps").classes("ws-action-secondary")
                    ui.link("Open full Health Burden workspace", f"/health-burden?study_area_id={selected_id}").classes("context-link")
            with ui.expansion(f"Source limitations ({len(context.limitations)})").props("dense").classes("w-full hr-secondary-disclosure"):
                for limitation in context.limitations:
                    ui.label(f"• {limitation}").classes("ws-muted")

        def priority_request_from_state() -> HealthPriorityRequest:
            weights = cast(PriorityWeights | None, state.active_filters.get("priority_weights"))
            weights = weights or PriorityWeights()
            threshold_value = int(state.active_filters.get("priority_threshold", threshold_minutes))
            allow_partial = bool(state.active_filters.get("priority_allow_partial", True))
            return HealthPriorityRequest(
                study_area_id=selected_id or "",
                threshold_minutes=threshold_value,
                allow_partial=allow_partial,
                weights=weights,
            )

        def get_priority_result(request: HealthPriorityRequest) -> HealthPriorityResult:
            key = (request.threshold_minutes, request.allow_partial, request.weights.model_dump_json())
            if key not in priority_cache:
                priority_cache[key] = compute_health_priority(request)
            result = priority_cache[key]
            state.current_analysis["priority_result"] = result
            state.current_analysis_status = "ready"
            return result

        async def run_sensitivity() -> None:
            request = priority_request_from_state()
            key = (request.threshold_minutes, request.allow_partial, request.weights.model_dump_json())
            state.current_analysis_status = "running"
            render_panel.refresh()
            try:
                result = await asyncio.to_thread(analyze_priority_sensitivity, request)
                sensitivity_cache[key] = result
                state.current_analysis["priority_sensitivity"] = result
                state.current_analysis_status = "ready"
            except Exception:
                logger.exception("Priority sensitivity failed in workspace")
                notify("Sensitivity analysis could not be completed.", type="negative")
                state.current_analysis_status = "error"
            finally:
                render_panel.refresh()

        def apply_priority_filters(threshold_value: object, allow_partial_value: object, weights_values: tuple[object, ...]) -> None:
            try:
                weights = PriorityWeights(
                    health_burden=float(cast(float, weights_values[0])),
                    population_exposure=float(cast(float, weights_values[1])),
                    accessibility_gap=float(cast(float, weights_values[2])),
                    capacity_deficit=float(cast(float, weights_values[3])),
                )
                request = HealthPriorityRequest(
                    study_area_id=selected_id or "",
                    threshold_minutes=int(cast(int, threshold_value)),
                    allow_partial=bool(allow_partial_value),
                    weights=weights,
                )
            except Exception as error:
                notify(str(error), type="negative")
                return
            state.active_filters.update(
                priority_threshold=request.threshold_minutes,
                priority_allow_partial=request.allow_partial,
                priority_weights=request.weights,
            )
            # Invalidate sensitivity for the changed scenario.
            state.current_analysis.pop("priority_sensitivity", None)
            try:
                get_priority_result(request)
            except Exception as error:
                notify(str(error), type="negative")
                return
            render_panel.refresh()

        def render_priority_panel() -> None:
            if selected_id is None:
                ui.label("Select an authorized study area to assess priority.").classes("ws-card ws-card-warn")
                return
            request = priority_request_from_state()
            try:
                result = get_priority_result(request)
            except Exception as error:
                ui.label(f"Priority assessment unavailable: {error}").classes("ws-card ws-card-error")
                return
            weights = request.weights
            with ui.expansion("Scenario, threshold & weights", icon="tune").props("dense").classes("w-full hr-secondary-disclosure"):
                with ui.element("div").classes("ws-form-grid").style("padding:6px 2px 2px"):
                    threshold_select = ui.select(
                        options={t: f"{t} min" for t in (15, 30, 45, 60, 90, 120)},
                        value=request.threshold_minutes,
                        label="Threshold",
                    ).props("dense outlined")
                    partial_check = ui.checkbox("Allow partial score", value=request.allow_partial)
                    wb = ui.number("Health burden weight", value=weights.health_burden, min=0.0, max=1.0, step=0.05).props("dense outlined")
                    we = ui.number("Population weight", value=weights.population_exposure, min=0.0, max=1.0, step=0.05).props("dense outlined")
                    wa = ui.number("Access gap weight", value=weights.accessibility_gap, min=0.0, max=1.0, step=0.05).props("dense outlined")
                    wc = ui.number("Capacity weight", value=weights.capacity_deficit, min=0.0, max=1.0, step=0.05).props("dense outlined")
                ui.button(
                    "Apply scenario",
                    icon="check",
                    on_click=lambda: apply_priority_filters(threshold_select.value, partial_check.value, (wb.value, we.value, wa.value, wc.value)),
                ).props("no-caps unelevated").classes("ws-action-primary")
            _render_priority_section(result)
            if bundle is not None and bundle.accessibility_evidence is not None:
                render_accessibility_context(
                    bundle.accessibility_evidence,
                    threshold_minutes=request.threshold_minutes,
                    heading="Accessibility input context",
                )
            with ui.element("div").classes("ws-card"):
                ui.label("Map overlay").classes("ws-section-title")
                ui.label("The population priority screen layer shows modeled population not demonstrated within the threshold. It is separate from the weighted Health Priority Index.").classes("ws-muted")
                with ui.element("div").classes("ws-actions").style("margin-top:9px"):
                    visible = state.active_layers.get("priority", False)
                    ui.button(
                        "Hide priority screen overlay" if visible else "Show priority screen overlay",
                        icon="visibility_off" if visible else "visibility",
                        on_click=lambda: toggle_layer_action("priority"),
                    ).props("no-caps unelevated" if not visible else "no-caps outline").classes("ws-action-primary" if not visible else "ws-action-secondary")
            with ui.element("div").classes("ws-card"):
                ui.label("Priority weight sensitivity").classes("ws-section-title")
                ui.label("Tests methodological weighting only; missing dimensions are never converted to zero.").classes("ws-muted")
                key = (request.threshold_minutes, request.allow_partial, request.weights.model_dump_json())
                sensitivity = sensitivity_cache.get(key)
                if sensitivity is not None:
                    with ui.element("div").classes("ws-table-wrap").style("margin-top:8px"):
                        rows = "".join(
                            f"<tr><td>{html.escape(str(scenario.name))}</td><td>{scenario.overall_score:.1f}</td><td>{scenario.score_difference:+.1f}</td><td>{'Partial' if scenario.is_partial_score else 'Complete'}</td></tr>"
                            for scenario in sensitivity.scenarios
                        )
                        ui.html(f'<table class="ws-table"><thead><tr><th>Scenario</th><th>Score</th><th>Change</th><th>Status</th></tr></thead><tbody>{rows}</tbody></table>', sanitize=False)
                    for note in sensitivity.notes:
                        ui.label(f"• {note}").classes("ws-muted")
                elif state.current_analysis_status == "running":
                    with ui.element("div").classes("ws-actions").style("margin-top:8px"):
                        ui.spinner(size="18px", color="primary")
                        ui.label("Calculating sensitivity scenarios…").classes("ws-muted")
                else:
                    ui.button("Run sensitivity analysis", icon="query_stats", on_click=lambda: asyncio.create_task(run_sensitivity())).props("no-caps outline").classes("ws-action-secondary").style("margin-top:8px")
            with ui.element("div").classes("ws-actions"):
                ui.link("Compatibility: full Health Priority workspace", f"/health-priority?study_area_id={selected_id}&threshold={request.threshold_minutes}").classes("context-link")

        def render_accessibility_panel() -> None:
            if bundle is None or selected_id is None:
                ui.label("Accessibility results are unavailable for this study area.").classes("ws-card ws-card-warn")
                return
            evidence = bundle.accessibility_evidence
            if evidence is None:
                if bundle.accessibility_status == LayerStatus.STALE:
                    ui.label(
                        "Accessibility results are hidden because the persisted analysis is "
                        f"stale or its provenance cannot be verified. {bundle.accessibility_note}"
                    ).classes("ws-card ws-card-warn")
                else:
                    ui.label(
                        "Accessibility results and their analytical context are unavailable "
                        "for this study area."
                    ).classes("ws-card ws-card-warn")
                ui.link("Compatibility: full Accessibility workspace", "/accessibility").classes(
                    "context-link"
                )
                return
            row = evidence.row_for(threshold_minutes)
            if row is None:
                ui.label(
                    f"No persisted coverage row is available for {threshold_minutes} minutes. "
                    "Choose a stored threshold in the full Accessibility workspace."
                ).classes("ws-card ws-card-warn")
                ui.link("Open Accessibility workspace", "/accessibility").classes("context-link")
                return
            mean_seconds = row.weighted_mean_travel_time_s
            with ui.element("div").classes("ws-kpi-grid"):
                for label, value, note in (
                    (
                        "Modeled coverage",
                        (
                            f"{row.coverage_percent:.1f}%"
                            if row.coverage_percent is not None
                            else "Unavailable"
                        ),
                        f"Within {row.threshold_minutes} min · persisted analysis",
                    ),
                    (
                        "Covered modeled population",
                        (
                            f"{row.covered_population:,.0f}"
                            if row.covered_population is not None
                            else "Unavailable"
                        ),
                        "Not a census count",
                    ),
                    (
                        "Mean modeled travel time",
                        (
                            f"{mean_seconds / 60.0:.1f} min"
                            if mean_seconds is not None
                            else "Unavailable"
                        ),
                        "Population-weighted modeled estimate",
                    ),
                    (
                        "Included mapped facilities",
                        (
                            f"{evidence.included_facility_count:,}"
                            if evidence.included_facility_count is not None
                            else "Unavailable"
                        ),
                        ", ".join(evidence.facility_categories) or "Categories unavailable",
                    ),
                ):
                    with ui.element("div").classes("ws-kpi"):
                        ui.label(label).classes("ws-kpi-label")
                        ui.label(value).classes("ws-kpi-value")
                        ui.label(note).classes("ws-kpi-note")
            render_accessibility_context(
                evidence,
                threshold_minutes=row.threshold_minutes,
                heading="Accessibility analytical context",
            )
            if evidence.coverage:
                ui.label("Persisted coverage thresholds").classes("ws-section-title")
                with ui.element("div").classes("ws-table-wrap"):
                    body_parts: list[str] = []
                    for coverage_row in evidence.coverage:
                        time_seconds = coverage_row.weighted_mean_travel_time_s
                        time_text = (
                            f"{time_seconds / 60.0:.1f} min"
                            if time_seconds is not None
                            else "—"
                        )
                        coverage_text = (
                            f"{coverage_row.coverage_percent:.2f}%"
                            if coverage_row.coverage_percent is not None
                            else "Unavailable"
                        )
                        covered_text = (
                            f"{coverage_row.covered_population:,.0f}"
                            if coverage_row.covered_population is not None
                            else "Unavailable"
                        )
                        body_parts.append(
                            "<tr>"
                            f"<td>{coverage_row.threshold_minutes} min</td>"
                            f"<td>{coverage_text}</td>"
                            f"<td>{covered_text}</td>"
                            f"<td>{time_text}</td></tr>"
                        )
                    body_rows = "".join(body_parts)
                    ui.html(f'<table class="ws-table"><thead><tr><th>Threshold</th><th>Coverage</th><th>Covered population</th><th>Mean modeled time</th></tr></thead><tbody>{body_rows}</tbody></table>', sanitize=False)
            with ui.element("div").classes("ws-card"):
                ui.label("Map overlay").classes("ws-section-title")
                ui.label(f"Cells currently mounted on the map use the persisted {threshold_minutes}-minute analysis. Changing thresholds for a new run requires the full Accessibility workspace.").classes("ws-muted")
                with ui.element("div").classes("ws-actions").style("margin-top:9px"):
                    visible = state.active_layers.get("accessibility", False)
                    ui.button(
                        "Hide accessibility overlay" if visible else "Show accessibility overlay",
                        icon="visibility_off" if visible else "visibility",
                        on_click=lambda: toggle_layer_action("accessibility"),
                    ).props("no-caps unelevated" if not visible else "no-caps outline").classes("ws-action-primary" if not visible else "ws-action-secondary")
            with ui.element("div").classes("ws-card"):
                ui.label("Modeled outputs · not observed travel").classes("ws-section-title")
                ui.label("Travel times are modeled from mapped facilities and configured road inputs. Service availability and capacity are not verified by this layer.").classes("ws-muted")
            limitations = [item for item in evidence.limitations if item.strip()]
            if limitations:
                with ui.expansion(f"Model limitations ({len(limitations)})").props("dense").classes("w-full hr-secondary-disclosure"):
                    for item in limitations:
                        ui.label(f"• {item}").classes("ws-muted")
            ui.link("Compatibility: full Accessibility workspace", "/accessibility").classes("context-link")

        # ---- Resource Planning workflow ------------------------------------------------
        def active_baseline_obj() -> Any | None:
            if planning["inputs"] is None:
                return None
            return next(
                (
                    baseline
                    for baseline in compatible_baselines(planning["inputs"])
                    if baseline.baseline_id == planning["baseline_id"]
                ),
                None,
            )

        def active_candidate_obj() -> Any | None:
            return next(
                (
                    candidate
                    for candidate in compatible_candidate_sets(active_baseline_obj())
                    if candidate.candidate_set_id == planning["candidate_id"]
                ),
                None,
            )

        async def load_planning_inputs() -> None:
            if planning["loading"] or planning["loaded"] or selected_id is None:
                return
            planning["started"] = True
            planning["loading"] = True
            planning["error"] = None
            render_panel.refresh()
            try:
                with root:
                    inputs = await get_optimization_inputs(selected_id)
                planning["inputs"] = inputs
                baselines = compatible_baselines(inputs)
                baseline = baselines[0] if baselines else None
                candidates = compatible_candidate_sets(baseline)
                candidate = candidates[0] if candidates else None
                routes = compatible_routing_relations(candidate)
                route = routes[0] if routes else None
                planning["baseline_id"] = baseline.baseline_id if baseline else None
                planning["candidate_id"] = candidate.candidate_set_id if candidate else None
                planning["route_id"] = route.routing_relation_id if route else None
                minimum = candidate.minimum_compatible_threshold_seconds if candidate and candidate.minimum_compatible_threshold_seconds is not None else 0.0
                planning["threshold"] = float(minimum)
                planning["loaded"] = True
            except ResourcePlanningApiError as error:
                planning["error"] = error.message
            except Exception:
                logger.exception("Planning inputs failed to load in workspace")
                planning["error"] = "Planning inputs could not be loaded. Try again."
            finally:
                planning["loading"] = False
                render_panel.refresh()

        def reset_planning_dependents(baseline_id: str | None) -> None:
            planning["baseline_id"] = baseline_id
            baseline = active_baseline_obj()
            candidates = compatible_candidate_sets(baseline)
            candidate = candidates[0] if candidates else None
            planning["candidate_id"] = candidate.candidate_set_id if candidate else None
            routes = compatible_routing_relations(candidate)
            route = routes[0] if routes else None
            planning["route_id"] = route.routing_relation_id if route else None
            minimum = candidate.minimum_compatible_threshold_seconds if candidate and candidate.minimum_compatible_threshold_seconds is not None else 0.0
            planning["threshold"] = float(minimum)
            planning["validated"] = None
            planning["message"] = ""

        def reset_planning_candidate(candidate_id: str | None) -> None:
            planning["candidate_id"] = candidate_id
            candidate = active_candidate_obj()
            routes = compatible_routing_relations(candidate)
            route = routes[0] if routes else None
            planning["route_id"] = route.routing_relation_id if route else None
            minimum = candidate.minimum_compatible_threshold_seconds if candidate and candidate.minimum_compatible_threshold_seconds is not None else 0.0
            planning["threshold"] = float(minimum)
            planning["validated"] = None
            planning["message"] = ""

        def build_planning_request() -> Any:
            if not all((planning["baseline_id"], planning["candidate_id"], planning["route_id"])):
                raise ValueError("Select a compatible baseline, candidate set, and routing relation.")
            candidate = active_candidate_obj()
            minimum = candidate.minimum_compatible_threshold_seconds if candidate and candidate.minimum_compatible_threshold_seconds is not None else 0.0
            return make_scenario_request(
                selected_id or "",
                str(planning["baseline_id"]),
                str(planning["candidate_id"]),
                str(planning["route_id"]),
                planning["p"],
                planning["threshold"],
                minimum,
            )

        async def validate_planning() -> None:
            if planning["running"]:
                return
            planning["error"] = None
            try:
                request = build_planning_request()
            except ValueError as error:
                planning["error"] = str(error)
                render_panel.refresh()
                return
            planning["running"] = True
            planning["message"] = "Validating scenario inputs against the API…"
            render_panel.refresh()
            try:
                with root:
                    validation = await validate_scenario(request)
                planning["validated"] = validation
                planning["message"] = f"Scenario valid · {validation.eligible_candidate_count} eligible candidate(s) · {validation.routing_demand_count} routed demand cell(s)."
            except ResourcePlanningApiError as error:
                planning["error"] = error.message
                planning["message"] = ""
            except Exception:
                logger.exception("Planning validation failed in workspace")
                planning["error"] = "The scenario could not be validated. Review the inputs."
                planning["message"] = ""
            finally:
                planning["running"] = False
                render_panel.refresh()

        def request_planning_confirmation() -> None:
            try:
                request = build_planning_request()
            except ValueError as error:
                planning["error"] = str(error)
                render_panel.refresh()
                return
            planning["message"] = ""
            state.open_dialog(
                "planning_run",
                request=request,
                title="Run resource optimization?",
                body=(
                    f"Run the existing optimization engine for {request.p} hypothetical site(s) "
                    f"at a {request.threshold_seconds:g}-second threshold. "
                    "The solver may take time; the map stays mounted and results are hypothetical planning candidates."
                ),
                confirm_label="Run optimization",
            )
            render_dialog.refresh()

        async def confirm_planning_run() -> None:
            dialog = state.active_dialog or {}
            request = dialog.get("request")
            state.close_dialog()
            render_dialog.refresh()
            if request is None:
                return
            planning["running"] = True
            planning["error"] = None
            planning["message"] = "Optimization is running against validated persisted inputs…"
            planning["solution"] = None
            render_panel.refresh()
            try:
                with root:
                    result = await solve_scenario(request)
                planning["solution"] = result
                planning["message"] = "Optimization completed and returned persisted solution metadata."
                state.current_analysis["planning_solution"] = result.model_dump(mode="json")
                geojson: dict[str, object] = {
                    "type": "FeatureCollection",
                    "features": [
                        {
                            "type": "Feature",
                            "geometry": {"type": "Point", "coordinates": [float(site.longitude), float(site.latitude)]},
                            "properties": {
                                "category": "temporary_optimization_site",
                                "candidate_id": site.candidate_id,
                                "color": "#D97706",
                                "tooltip": f"<strong>Optimization result · hypothetical site</strong><br>{html.escape(site.candidate_id[:12])}",
                            },
                        }
                        for site in result.selected_sites
                    ],
                }
                overlays.register_temporary(
                    "planning-result",
                    label="Optimization result (temporary, hypothetical)",
                    geojson=geojson,
                    legend=({"label": f"Returned hypothetical site ({len(result.selected_sites)})", "color": "#D97706"},),
                    provenance=f"Temporary overlay · solution {result.solution_id[:12]} · baseline {result.baseline_id[:8]} · not a saved source layer",
                )
                js(f"window.HRWorkspace && HRWorkspace.registerOverlay('planning-result', {json_for_map(geojson)}, {{color:'#D97706', radius:10}});")
                render_legend.refresh()
            except ResourcePlanningApiError as error:
                planning["error"] = error.message
                planning["message"] = ""
            except Exception:
                logger.exception("Workspace optimization request failed")
                planning["error"] = "The optimization request could not be completed. Review the inputs and try again."
                planning["message"] = ""
            finally:
                planning["running"] = False
                if state.active_tool == "planning":
                    render_panel.refresh()

        def render_planning_panel() -> None:
            if selected_id is None:
                ui.label("Select an authorized study area before planning.").classes("ws-card ws-card-warn")
                return
            if planning["loading"] or not planning["loaded"] and not planning["error"]:
                with ui.element("div").classes("ws-card ws-actions"):
                    ui.spinner(size="20px", color="primary")
                    ui.label("Loading compatible planning inputs only for the selected study area…").classes("ws-muted")
                return
            if planning["error"] and not planning["loaded"]:
                ui.label(str(planning["error"])).classes("ws-card ws-card-error")
                def retry() -> None:
                    planning["error"] = None
                    planning["started"] = True
                    asyncio.create_task(load_planning_inputs())
                ui.button("Try again", icon="refresh", on_click=retry).props("no-caps outline").classes("ws-action-secondary")
                return
            inputs = planning["inputs"]
            if inputs is None:
                return
            baselines = compatible_baselines(inputs)
            if not baselines:
                with ui.element("div").classes("ws-card ws-card-warn"):
                    ui.label("No compatible planning artifacts are available for this study area.").classes("ws-section-title")
                    ui.label("Only compatible persisted baselines, candidate sets, and fully routed relations can be selected. Incompatible or missing artifacts are never substituted.").classes("ws-muted")
                return
            candidate = active_candidate_obj()
            ui.label("1 · Validated inputs").classes("ws-section-title")
            baseline_options = {b.baseline_id: f"{b.baseline_label or b.baseline_id} · {b.data_classification or 'classification unavailable'}" for b in baselines}
            def on_baseline_change(event: Any) -> None:
                reset_planning_dependents(str(event.value))
                render_panel.refresh()

            def on_candidate_change(event: Any) -> None:
                reset_planning_candidate(str(event.value))
                render_panel.refresh()

            ui.select(baseline_options, value=planning["baseline_id"], label="Compatible baseline", on_change=on_baseline_change).props("dense outlined").classes("w-full")
            candidates = compatible_candidate_sets(active_baseline_obj())
            candidate_options = {c.candidate_set_id: f"{c.candidate_set_id} · {c.eligible_candidate_count or 0} eligible · min {c.minimum_compatible_threshold_seconds:g} s" for c in candidates if c.minimum_compatible_threshold_seconds is not None}
            ui.select(candidate_options, value=planning["candidate_id"], label="Compatible candidate set", on_change=on_candidate_change).props("dense outlined").classes("w-full")
            routes = compatible_routing_relations(active_candidate_obj())
            route_options = {r.routing_relation_id: f"{r.routing_relation_id} · {r.reachable_pair_count or 0} reachable pairs" for r in routes}
            ui.select(route_options, value=planning["route_id"], label="Complete routing relation", on_change=lambda e: (planning.update(route_id=str(e.value), validated=None, message=""), render_panel.refresh())).props("dense outlined").classes("w-full")
            with ui.element("div").classes("ws-form-grid"):
                ui.number("Hypothetical sites (p)", value=planning["p"], min=1, step=1, on_change=lambda e: planning.update(p=e.value)).props("dense outlined")
                ui.number("Travel-time threshold (seconds)", value=planning["threshold"], min=(candidate.minimum_compatible_threshold_seconds if candidate and candidate.minimum_compatible_threshold_seconds is not None else 0.0), step=30, on_change=lambda e: planning.update(threshold=e.value, validated=None)).props("dense outlined")
            if candidate and candidate.minimum_compatible_threshold_seconds is not None:
                ui.label(f"Minimum supported threshold: {candidate.minimum_compatible_threshold_seconds:g} seconds.").classes("ws-muted")
            if planning["message"]:
                ui.label(str(planning["message"])).classes("ws-card ws-card-ok")
            if planning["error"]:
                ui.label(str(planning["error"])).classes("ws-card ws-card-error")
            with ui.element("div").classes("ws-actions"):
                ui.button("Validate scenario", icon="fact_check", on_click=lambda: asyncio.create_task(validate_planning())).props("no-caps outline").classes("ws-action-secondary")
                ui.button("Run Optimization", icon="play_arrow", on_click=request_planning_confirmation).props("no-caps unelevated").classes("ws-action-primary")
                if planning["running"]:
                    ui.spinner(size="18px", color="primary")
            with ui.element("div").classes("ws-card"):
                ui.label("Constraints & review").classes("ws-section-title")
                ui.label("Only compatible persisted artifacts are selectable. Candidate locations are hypothetical; population is modeled. Results require human review and field validation and are not a clinical decision system.").classes("ws-muted")
                if bundle is not None and bundle.optimization_solutions:
                    visible = state.active_layers.get("optimization", False)
                    ui.label(f"Persisted planning layer available ({len(bundle.optimization_solutions)} solution(s)). Historical and incompatible artifacts are labelled distinctly.").classes("ws-muted").style("margin-top:7px")
                    ui.button("Hide persisted planning layer" if visible else "Show persisted planning layer", icon="visibility_off" if visible else "visibility", on_click=lambda: toggle_layer_action("optimization")).props("no-caps outline").classes("ws-action-secondary").style("margin-top:6px")
            solution = cast(Any | None, planning["solution"])
            if solution is not None:
                with ui.element("div").classes("ws-card ws-card-ok"):
                    ui.label("Optimization result").classes("ws-section-title")
                    ui.label(f"Status: {solution.solver_status} · {solution.selected_site_count} hypothetical site(s) · solution {solution.solution_id[:12]}").classes("ws-muted")
                with ui.element("div").classes("ws-kpi-grid"):
                    for label, value, note in (
                        ("Newly covered modeled population", f"{solution.newly_covered_population:,.0f}", "Compared with its own baseline"),
                        ("Total coverage after optimization", f"{solution.total_coverage_percent_of_modeled_population:.1f}%", "Modeled, hypothetical sites"),
                        ("Baseline coverage", f"{solution.baseline_coverage_percent_of_modeled_population:.1f}%", "Validated baseline"),
                        ("Coverage gain", f"+{solution.coverage_gain_percentage_points:.1f} pp", "Percentage points"),
                    ):
                        with ui.element("div").classes("ws-kpi"):
                            ui.label(label).classes("ws-kpi-label")
                            ui.label(value).classes("ws-kpi-value")
                            ui.label(note).classes("ws-kpi-note")
                with ui.element("div").classes("ws-actions"):
                    ui.button("Zoom to result", icon="my_location", on_click=lambda: js("window.HRWorkspace && HRWorkspace.zoomToOverlay('planning-result');")).props("no-caps outline").classes("ws-action-secondary")
                    ui.button("Clear temporary overlay", icon="layers_clear", on_click=lambda: remove_temporary_overlay("planning-result")).props("no-caps outline").classes("ws-action-secondary")
            elif state.map_overlays.get("planning-result"):
                overlay = state.map_overlays["planning-result"]
                ui.label("A temporary optimization result is active on the map and in the Layers tool.").classes("ws-card ws-card-warn")
                with ui.element("div").classes("ws-actions"):
                    ui.button("Zoom to result", icon="my_location", on_click=lambda: js("window.HRWorkspace && HRWorkspace.zoomToOverlay('planning-result');")).props("no-caps outline").classes("ws-action-secondary")
                    ui.button("Clear temporary overlay", icon="layers_clear", on_click=lambda: remove_temporary_overlay("planning-result")).props("no-caps outline").classes("ws-action-secondary") if overlay else None
            ui.link("Compatibility: full Resource Planning workspace", f"/resource-planning?study_area_id={selected_id}").classes("context-link")

        # ---- Data Explorer ------------------------------------------------------------
        def render_data_panel() -> None:
            if selected_id is None:
                ui.label("Select an authorized study area to inspect datasets.").classes("ws-card ws-card-warn")
                return
            try:
                all_records = list_catalog(selected_id)
            except Exception:
                all_records = []
            selected_class = str(state.active_filters.get("data_classification", "all"))
            records = [r for r in all_records if selected_class == "all" or r.classification.value == selected_class]
            validated = sum(1 for r in all_records if r.validation_status.value == "validated")
            real_count = sum(1 for r in all_records if r.classification.value == "real")
            synthetic_count = sum(1 for r in all_records if r.classification.value == "synthetic")
            with ui.element("div").classes("ws-kpi-grid"):
                for label, value, note in (
                    ("Datasets", str(len(all_records)), "Catalogued for this area"),
                    ("Validated records", str(validated), "Catalog validation only"),
                    ("Real / synthetic", f"{real_count} / {synthetic_count}", "Never silently mixed"),
                    ("Shown", str(len(records)), "After classification filter"),
                ):
                    with ui.element("div").classes("ws-kpi"):
                        ui.label(label).classes("ws-kpi-label")
                        ui.label(value).classes("ws-kpi-value")
                        ui.label(note).classes("ws-kpi-note")
            ui.select({"all": "All classifications", "real": "Real data", "synthetic": "Synthetic demonstration"}, value=selected_class, label="Classification filter", on_change=lambda e: (state.active_filters.update(data_classification=str(e.value)), render_panel.refresh())).props("dense outlined").classes("w-full")
            rows_html = "".join(
                "<tr>"
                f"<td><strong>{html.escape(r.dataset_name)}</strong><br><span class=\"ws-muted\">{html.escape(r.dataset_id)}</span></td>"
                f"<td>{html.escape(r.classification.value)}</td><td>{html.escape(r.source_organization)}</td>"
                f"<td>{html.escape(r.availability_status.value)}</td><td>{html.escape(r.validation_status.value)}</td></tr>"
                for r in records
            ) or '<tr><td colspan="5">No datasets match this filter.</td></tr>'
            with ui.element("div").classes("ws-table-wrap"):
                ui.html(f'<table class="ws-table"><thead><tr><th>Dataset</th><th>Class</th><th>Source</th><th>Availability</th><th>Validation</th></tr></thead><tbody>{rows_html}</tbody></table>', sanitize=False)
            ui.label("Dataset catalogue · provenance preserved").classes("ws-muted")
            classes_present = {r.classification for r in all_records}
            default_class: str | None = None
            if len(classes_present) == 1:
                default_class = next(iter(classes_present)).value
            stored_class = state.active_filters.get("import_classification")
            if isinstance(stored_class, str) and stored_class in {c.value for c in DataClassification}:
                default_class = stored_class
            with ui.element("div").classes("ws-card"):
                ui.label("Import local dataset").classes("ws-section-title")
                ui.label("Stored as downloaded, not validated. Accepted: CSV, GeoJSON, JSON. Existing schemas and validation rules apply.").classes("ws-muted")
                class_select = ui.select(
                    {"real": "Real data", "synthetic": "Synthetic demonstration"},
                    value=default_class,
                    label="Import classification",
                    on_change=lambda e: state.active_filters.update(import_classification=str(e.value)),
                ).props("dense outlined").classes("w-full").style("margin-top:8px")

                async def handle_workspace_upload(event: UploadEventArguments) -> None:
                    if import_state["busy"]:
                        notify("An import is already in progress.", type="warning")
                        return
                    import_state["busy"] = True
                    try:
                        selected_classification = class_select.value
                        if selected_classification not in {"real", "synthetic"}:
                            raise LocalImportError("Select the import classification before uploading.")
                        content = await event.file.read()
                        await asyncio.to_thread(import_uploaded_dataset, event.file.name, content, selected_id, DataClassification(str(selected_classification)))
                    except LocalImportError as error:
                        notify(error.user_message, type="negative")
                    except (OSError, RuntimeError, TypeError, ValueError):
                        logger.exception("Workspace data import failed")
                        notify("The file could not be processed or saved. Check it and try again.", type="negative")
                    else:
                        notify("Imported as downloaded; validation has not been assessed.", type="positive")
                        render_panel.refresh()
                    finally:
                        import_state["busy"] = False

                ui.upload(label="Import data", auto_upload=True, on_upload=handle_workspace_upload).props('accept=.csv,.geojson,.json').classes("data-upload w-full").style("margin-top:8px")
            ui.link("Compatibility: full Data & sources workspace", f"/data?study_area_id={selected_id}").classes("context-link")

        # ---- Administration -----------------------------------------------------------
        def render_admin_panel() -> None:
            if principal.role not in ADMIN_ROLES:
                ui.label("You do not have permission to administer this organization.").classes("ws-card ws-card-error")
                return
            try:
                users = list_organization_users(principal)
            except PermissionError:
                ui.label("User administration is not available for this role.").classes("ws-card ws-card-error")
                return
            ui.label("Organization users").classes("ws-section-title")
            ui.label(f"{len(users)} account(s) visible to your administrator role.").classes("ws-muted")
            rows_html = "".join(
                f"<tr><td><strong>{html.escape(u.display_name)}</strong><br><span class=\"ws-muted\">{html.escape(u.email)}</span></td><td>{html.escape(_ROLE_LABELS.get(u.role, u.role.value))}</td></tr>"
                for u in users
            ) or '<tr><td colspan="2">No users are provisioned.</td></tr>'
            with ui.element("div").classes("ws-table-wrap"):
                ui.html(f'<table class="ws-table"><thead><tr><th>User</th><th>Role</th></tr></thead><tbody>{rows_html}</tbody></table>', sanitize=False)
            with ui.element("div").classes("ws-card"):
                ui.label("Provision organization user").classes("ws-section-title")
                ui.label("Public registration stays disabled. New accounts belong to your organization and receive a temporary password.").classes("ws-muted")
                email = ui.input("Email").props("outlined dense autocomplete=off type=email").classes("w-full").style("margin-top:8px")
                display = ui.input("Display name").props("outlined dense autocomplete=off").classes("w-full")
                password = ui.input("Temporary password", password=True, password_toggle_button=True).props("outlined dense autocomplete=new-password").classes("w-full")
                role = ui.select({Role.ORGANIZATION_ADMIN.value: "Organization Administrator", Role.HEALTH_ANALYST.value: "Health Analyst", Role.VIEWER.value: "Viewer"}, value=Role.HEALTH_ANALYST.value, label="Role").props("dense outlined").classes("w-full")
                admin_status = ui.label("").classes("ws-muted")

                def provision() -> None:
                    try:
                        user = create_organization_user(
                            principal=principal,
                            email=str(email.value or "").strip(),
                            display_name=str(display.value or "").strip(),
                            password=str(password.value or ""),
                            role=Role(str(role.value)),
                        )
                    except (PermissionError, ValueError) as error:
                        admin_status.set_text(str(error) or "User provisioning failed.")
                        admin_status.classes(add="ws-card-error")
                    else:
                        admin_status.set_text(f"User provisioned: {user.email}")
                        notify("User provisioned.", type="positive")
                        render_panel.refresh()

                ui.button("Provision user", icon="person_add", on_click=provision).props("no-caps outline").classes("ws-action-secondary").style("margin-top:8px")
                admin_status.classes("ws-muted")
            with ui.element("div").classes("ws-card"):
                ui.label("Platform").classes("ws-section-title")
                ui.label("Diagnostics and account administration remain protected by the existing role checks.").classes("ws-muted")
                with ui.element("div").classes("ws-actions").style("margin-top:8px"):
                    if principal.role == Role.PLATFORM_ADMIN:
                        ui.link("Technical diagnostics", "/status").classes("context-link")
                    ui.link("Full user management", "/admin/users").classes("context-link")

        def render_account_panel() -> None:
            initials = "".join(part[0].upper() for part in principal.display_name.split()[:2]) or "HR"
            with ui.element("div").classes("ws-card"):
                with ui.element("div").classes("ws-layer-feature-head"):
                    with ui.element("div").classes("account-avatar account-avatar-large"):
                        ui.label(initials)
                    with ui.element("div"):
                        ui.label(principal.display_name).classes("ws-section-title")
                        ui.label(principal.email).classes("ws-muted")
                with ui.element("div").classes("ws-facility-grid"):
                    for label, value in (("Role", _ROLE_LABELS.get(principal.role, principal.role.value)), ("Organization", principal.organization_name), ("Session", "Authenticated · server-side"), ("Account", "Active")):
                        with ui.element("div").classes("ws-facility-fact"):
                            ui.label(label).classes("ws-muted")
                            ui.label(value).classes("ws-section-title")
            with ui.element("div").classes("ws-card"):
                ui.label("Account & session actions").classes("ws-section-title")
                ui.label("Identity, role, and organization scope are enforced by existing authenticated sessions.").classes("ws-muted")
                with ui.element("div").classes("ws-actions").style("margin-top:9px"):
                    ui.link("Profile & security", "/profile").classes("context-link context-link-primary")
                    ui.html('<button type="button" class="account-link account-signout ws-signout-button" data-hr-logout>Sign out</button>', sanitize=False)

        # ---- AI companion -------------------------------------------------------------
        async def submit_ai(question: str) -> None:
            nonlocal ai_session_id, ai_loading, ai_error
            text = question.strip()
            if not text or ai_loading:
                return
            if ai_session_id is None:
                ai_session_id = create_agent_session(principal)
            ai_error = None
            ai_loading = True
            ai_history.append({"role": "user", "text": text})
            render_panel.refresh()
            try:
                response: AgentChatResponse = await asyncio.to_thread(
                    run_agent_turn,
                    AgentChatRequest(
                        message=text,
                        session_id=ai_session_id,
                        study_area_id=selected_id,
                        threshold_minutes=threshold_minutes,
                    ),
                    principal,
                )
                ai_history.append({"role": "assistant", "text": response.answer, "response": response})
                state.set_analysis("ai_last_intent", response.intent.value)
                overlay_id = _AI_AUTO_OVERLAYS.get(response.intent)
                if overlay_id and bundle is not None and bundle.layers[overlay_id].can_display and not state.active_layers.get(overlay_id, False):
                    set_layer_visibility(overlay_id, True, refresh_legend=True)
            except ValueError as error:
                logger.warning("Assistant request rejected: %s", error)
                ai_error = "The assistant session is unavailable. Clear the conversation and try again."
            except Exception:
                logger.exception("Assistant turn failed in workspace")
                ai_error = "The assistant could not complete this request. Try again; no result was inferred."
            finally:
                ai_loading = False
                render_panel.refresh()

        def clear_ai() -> None:
            nonlocal ai_session_id, ai_history, ai_error
            if ai_session_id is not None:
                try:
                    reset_agent_session(ai_session_id, principal)
                except Exception:
                    logger.warning("Could not reset assistant session", exc_info=True)
            ai_session_id = None
            ai_history = []
            ai_error = None
            render_panel.refresh()

        def render_ai_panel() -> None:
            territory = region_name
            if not ai_history and not ai_loading:
                with ui.element("div").classes("ws-card"):
                    ui.label("Ask about this study area").classes("ws-section-title")
                    ui.label("Answers use registered HealthReach tools, persisted snapshots, and explicit scope. The assistant receives the study area, not unsupported facility claims.").classes("ws-muted")
                    with ui.element("div").classes("ws-actions").style("margin-top:8px"):
                        for prompt in (
                            f"Which areas of {territory} should be investigated as healthcare priorities?",
                            f"What are the main reported health burdens in {territory}?",
                            "What are the main healthcare accessibility gaps?",
                            "What information is missing?",
                        ):
                            ui.button(prompt, on_click=lambda _e, q=prompt: asyncio.create_task(submit_ai(q))).props("flat no-caps align=left").classes("hb-example-btn")
            with ui.element("div").classes("ws-ai-log"):
                for message in ai_history:
                    if message["role"] == "user":
                        with ui.element("div").classes("hb-msg-user"):
                            ui.label("You").classes("hb-msg-role")
                            ui.label(str(message["text"])).classes("hb-msg-text")
                    else:
                        response = cast(AgentChatResponse | None, message.get("response"))
                        with ui.element("div").classes("hb-msg-agent"):
                            ui.label("HealthReach Assistant").classes("hb-msg-role")
                            ui.label(str(message["text"])).classes("hb-msg-text")
                            if response is not None:
                                mode = "LLM-assisted" if response.operating_mode.value == "llm_assisted" else "Deterministic"
                                ui.label(f"Mode: {mode} · Scope: {response.study_area_id or 'None'} · Tools: {len(response.tool_calls)}").classes("hb-msg-meta")
                                target_tool = _AI_TOOL_BY_INTENT.get(response.intent)
                                if target_tool and target_tool in allowed_ids:
                                    ui.button(
                                        f"Open {TOOL_BY_ID[target_tool].label} panel",
                                        icon="arrow_forward",
                                        on_click=lambda _e, target=target_tool: asyncio.create_task(open_tool(target)),
                                    ).props("flat no-caps dense").classes("ws-action-secondary").style("margin-top:4px")
                                overlay_layer = _AI_AUTO_OVERLAYS.get(response.intent)
                                if overlay_layer in ("priority", "accessibility") and bundle is not None:
                                    overlay_label = bundle.layers[overlay_layer].label
                                    ui.label(f"Map layer active: {overlay_label}").classes("ws-muted")
                                if response.evidence or response.tool_calls or response.limitations:
                                    with ui.expansion("Evidence, tools & limitations").props("dense").classes("w-full hr-secondary-disclosure"):
                                        for tool_call in response.tool_calls:
                                            ui.label(f"Tool: {tool_call.tool_name} ({tool_call.status})").classes("hmap-layer-meta")
                                        for evidence in response.evidence:
                                            ui.label(f"{evidence.title} · {evidence.geographic_level} · {evidence.value_summary}").classes("ws-muted")
                                        for source in response.source_references:
                                            ui.label(f"Source: {source}").classes("ws-muted")
                                        for limitation in response.limitations:
                                            ui.label(f"• {limitation}").classes("ws-muted")
                                if response.fallback_notice:
                                    ui.label(response.fallback_notice).classes("ws-card ws-card-warn")
            if ai_loading:
                with ui.element("div").classes("ws-card ws-actions"):
                    ui.spinner(size="19px", color="primary")
                    ui.label("Running authorized deterministic tools…").classes("ws-muted")
            if ai_error:
                ui.label(ai_error).classes("ws-card ws-card-error")
            with ui.element("div").classes("ws-card"):
                ai_input = ui.input(placeholder=f"Ask about {territory} health evidence…").props("outlined dense").classes("w-full")
                with ui.element("div").classes("ws-actions").style("margin-top:8px"):
                    ui.button("Send", icon="send", on_click=lambda: asyncio.create_task(submit_ai(str(ai_input.value or "")))).props("no-caps unelevated").classes("ws-action-primary")
                    ui.button("Clear & restart", icon="restart_alt", on_click=clear_ai).props("flat no-caps").classes("ws-action-secondary")
                ai_input.on("keydown.enter", lambda: asyncio.create_task(submit_ai(str(ai_input.value or ""))))

        # ---- Panel manager ------------------------------------------------------------
        @ui.refreshable
        def render_panel() -> None:
            tool_id = state.active_tool if state.active_tool != "explore" else "layers"
            tool = TOOL_BY_ID[tool_id]
            open_now = state.panel_open
            with (
                ui.element("aside")
                .props(f'id="ws-panel" role="dialog" aria-modal="false" aria-label="{html.escape(tool.label)} panel" aria-hidden="{str(not open_now).lower()}"' + ("" if open_now else " inert"))
                .classes("ws-panel ws-panel-" + tool_id)
            ):
                with ui.element("div").classes("ws-panel-header"):
                    with ui.element("div").classes("ws-panel-heading"):
                        ui.label("Workspace tool" if tool.primary else ("Administration" if tool_id == "admin" else "Account")).classes("ws-panel-eyebrow")
                        with ui.element("h2").classes("ws-panel-title"):
                            ui.label(tool.label)
                        ui.label(tool.description).classes("ws-panel-subtitle")
                    ui.button(icon="close", on_click=close_panel).props('flat round dense aria-label="Close tool panel"').classes("icon-button ws-panel-close")
                with ui.element("div").classes("ws-panel-body"):
                    if tool_id in ("layers", "explore"):
                        render_layers_panel()
                    elif tool_id == "ai":
                        render_ai_panel()
                    elif tool_id == "burden":
                        render_burden_panel()
                    elif tool_id == "priority":
                        render_priority_panel()
                    elif tool_id == "accessibility":
                        render_accessibility_panel()
                    elif tool_id == "planning":
                        render_planning_panel()
                    elif tool_id == "data":
                        render_data_panel()
                    elif tool_id == "admin":
                        render_admin_panel()
                    elif tool_id == "account":
                        render_account_panel()

        # ---- Bottom feature detail drawer ---------------------------------------------
        def detail_placeholder() -> None:
            if bundle is None:
                ui.label("Feature details are unavailable until validated study-area map data is loaded.").classes("ws-muted")
                return
            _render_kpi_strip(bundle)
            with ui.element("section").classes("context-section"):
                with ui.element("div").classes("context-section-label"):
                    ui.icon("insights").props("aria-hidden=true")
                    ui.label("Health priority index")
                ui.label("Select the study-area boundary or open the Health Priority tool to load the current assessment.").classes("context-note")
            with ui.element("section").classes("context-section"):
                with ui.element("div").classes("context-section-label"):
                    ui.icon("monitor_heart").props("aria-hidden=true")
                    ui.label("Health burden context (non-downscaled)")
                ui.label("Select the study-area boundary or open the Health Burden tool to load reported indicators.").classes("context-note")
                ui.link("Open Health Burden Workspace", f"/health-burden?study_area_id={selected_id}").classes("context-link")
            with ui.element("section").classes("context-section"):
                _render_provenance_and_limitations(bundle)

        def render_area_details() -> None:
            if bundle is None:
                return
            _render_kpi_strip(bundle)
            _render_health_priority_card(selected_id or "", threshold_minutes)
            _render_health_burden_context_card(selected_id or "")
            with ui.element("section").classes("context-section"):
                _render_provenance_and_limitations(bundle)
                ui.html('<button type="button" class="ai-cta ws-ai-link" data-ws-tool="ai"><span class="material-icons" aria-hidden="true">auto_awesome</span><div><strong>Ask AI about this area</strong><small>Opens the contextual AI panel without leaving the map.</small></div><span class="material-icons" aria-hidden="true">arrow_forward</span></button>', sanitize=False)

        def render_facility_details(facility: dict[str, Any]) -> None:
            name = html.escape(str(facility.get("name", "Unnamed mapped facility")))
            ftype = str(facility.get("facility_type", "unspecified")).replace("_", " ").title()
            with ui.element("div").classes("ws-layer-feature-head"):
                with ui.element("div").classes("facility-glyph"):
                    ui.icon("local_hospital").props("aria-hidden=true")
                with ui.element("div"):
                    ui.label(name).classes("ws-section-title")
                    ui.label(ftype).classes("ws-muted")
            with ui.element("div").classes("ws-facility-grid"):
                for label, value in (
                    ("Facility type (source)", ftype),
                    ("Mapped coordinates", f"{float(facility.get('latitude', 0)):.4f}°, {float(facility.get('longitude', 0)):.4f}°"),
                    ("Data classification", bundle.classification_label if bundle else "Unavailable"),
                    ("Operational verification", "Not verified"),
                ):
                    with ui.element("div").classes("ws-facility-fact"):
                        ui.label(label).classes("ws-muted")
                        ui.label(value).classes("ws-section-title")
            ui.label("Mapped location only. Service availability, staffing, capacity, and clinical suitability are not verified. Absence from the map does not prove absence of services.").classes("ws-card ws-card-warn").style("margin-top:10px")
            ui.label("Provenance: persisted facilities.geojson (WGS84) through the existing validated map bundle.").classes("ws-muted").style("margin-top:9px")

        def render_overlay_feature_details(feature: dict[str, Any]) -> None:
            layer_id = str(feature.get("layer_id", ""))
            props = cast(dict[str, Any], feature.get("properties", {}))
            meta = bundle.layers.get(layer_id) if bundle else None
            label = meta.label if meta else layer_id
            color = str(props.get("color", "#0EA5E9"))
            with ui.element("div").classes("ws-layer-feature-head"):
                ui.element("span").classes("ws-color-dot").style(f"background:{color};")
                with ui.element("div"):
                    ui.label(label).classes("ws-section-title")
                    ui.label("Selected mapped feature").classes("ws-muted")
            facts: list[tuple[str, str]] = []
            if props.get("band") is not None:
                facts.append(("Travel-time band", str(props["band"]).replace("-", "–").replace("_", " ")))
            if props.get("component") is not None:
                facts.append(("Screening component", str(props["component"]).replace("_", " ").title()))
            if props.get("population") is not None:
                try:
                    facts.append(("Modeled population", f"{float(props['population']):,.1f}"))
                except (TypeError, ValueError):
                    pass
            if not facts:
                facts.append(("Attributes", _strip_tooltip(props.get("tooltip")) or "No supported attributes beyond map styling."))
            with ui.element("div").classes("ws-facility-grid"):
                for key, value in facts:
                    with ui.element("div").classes("ws-facility-fact"):
                        ui.label(key).classes("ws-muted")
                        ui.label(value).classes("ws-section-title")
            if props.get("tooltip"):
                ui.label(_strip_tooltip(props["tooltip"])).classes("ws-card ws-muted").style("margin-top:10px")
            if meta is not None:
                ui.label(f"Provenance: {meta.provenance}. {meta.note}").classes("ws-muted").style("margin-top:9px")

        @ui.refreshable
        def render_detail() -> None:
            selected = state.selected_geographic_feature
            kind = str(selected.get("kind")) if selected else "placeholder"
            title: str = "Selected feature"
            eyebrow = "Map context"
            subtitle = "Select a boundary, facility, or analytical cell to inspect supported attributes."
            if kind == "area":
                title = region_name
                eyebrow = "Study-area detail"
                subtitle = f"{bundle.study_area.country_name if bundle else ''} · {bundle.classification_label if bundle else 'Unavailable'}"
            elif kind == "facility" and state.selected_facility:
                title = str(state.selected_facility.get("name", "Mapped facility"))
                eyebrow = "Facility detail"
                subtitle = "Mapped healthcare location · source attributes only"
            elif kind == "layer_feature" and selected:
                layer_id = str(selected.get("layer_id", ""))
                title = bundle.layers[layer_id].label if bundle and layer_id in bundle.layers else "Analytical feature"
                eyebrow = "Analytical feature"
                subtitle = "Selected cell attributes · no zoom or layer reset"
            with (
                ui.element("aside")
                .props('id="ws-detail-drawer" role="region" aria-label="Selected feature details" aria-hidden="true" inert')
                .classes("ws-detail-drawer")
            ):
                with ui.element("div").classes("ws-detail-header"):
                    with ui.element("div"):
                        ui.label(eyebrow).classes("ws-detail-eyebrow")
                        with ui.element("h2").classes("ws-detail-title"):
                            ui.label(title)
                        ui.label(subtitle).classes("ws-detail-subtitle")
                    ui.button(icon="close", on_click=close_detail).props('flat round dense aria-label="Close feature details"').classes("icon-button")
                with ui.element("div").classes("ws-detail-scroll"):
                    if kind == "area":
                        render_area_details()
                    elif kind == "facility" and state.selected_facility:
                        render_facility_details(state.selected_facility)
                    elif kind == "layer_feature" and selected:
                        render_overlay_feature_details(selected)
                    else:
                        detail_placeholder()

        # ---- Floating modal confirmation manager --------------------------------------
        @ui.refreshable
        def render_dialog() -> None:
            dialog_data = state.active_dialog
            if not dialog_data:
                return
            def cancel_dialog() -> None:
                state.close_dialog()
                render_dialog.refresh()

            with ui.dialog().props("persistent") as dialog, ui.card().classes("ws-modal-card"):
                ui.label("Confirm action").classes("ws-panel-eyebrow")
                ui.label(str(dialog_data.get("title", "Confirm"))).classes("ws-panel-title")
                ui.label(str(dialog_data.get("body", ""))).classes("ws-muted").style("margin:8px 0 14px")
                with ui.element("div").classes("ws-actions").style("justify-content:flex-end"):
                    ui.button("Cancel", on_click=cancel_dialog).props("flat no-caps")
                    ui.button(str(dialog_data.get("confirm_label", "Confirm")), on_click=lambda: asyncio.create_task(confirm_planning_run())).props("no-caps unelevated").classes("ws-action-primary")
            dialog.open()

        # ---- State-changing callbacks --------------------------------------------------
        def refresh_rail() -> None:
            for tool_id, button in rail_buttons.items():
                active = tool_id == state.active_tool
                if active:
                    button.classes(add="ws-active")
                    button.props('aria-pressed="true"')
                else:
                    button.classes(remove="ws-active")
                    button.props('aria-pressed="false"')

        async def open_tool(tool_id: str) -> None:
            if tool_id not in allowed_ids:
                notify("You do not have permission to open that tool.", type="warning")
                return
            state.open_tool(tool_id)
            root.props(f'data-active-tool="{tool_id}"')
            refresh_rail()
            if tool_id == "explore":
                root.classes(remove="ws-panel-open")
                js("window.HRWorkspace && (HRWorkspace.setPanelOpen(false), HRWorkspace.pushTool('explore'));")
                return
            root.classes(add="ws-panel-open")
            render_panel.refresh()
            js(f"window.HRWorkspace && (HRWorkspace.setPanelOpen(true), HRWorkspace.pushTool({json.dumps(tool_id)}));")
            if tool_id == "planning" and not planning["started"]:
                planning["started"] = True
                asyncio.create_task(load_planning_inputs())

        async def close_panel() -> None:
            state.close_panel()
            root.props('data-active-tool="explore"')
            root.classes(remove="ws-panel-open")
            refresh_rail()
            js("window.HRWorkspace && (HRWorkspace.setPanelOpen(false), HRWorkspace.pushTool('explore'));")

        def close_detail() -> None:
            state.clear_selection()
            render_detail.refresh()
            js("window.HRWorkspace && HRWorkspace.showDetail(false);")

        def handle_feature_selected(event: GenericEventArguments) -> None:
            args = cast(dict[str, Any], event.args or {})
            kind = str(args.get("kind", ""))
            if kind == "area":
                state.select_feature({"kind": "area", "id": selected_id})
            elif kind == "facility":
                raw_index = args.get("index")
                if not isinstance(raw_index, (int, str)):
                    return
                try:
                    index = int(raw_index)
                except (TypeError, ValueError):
                    return
                facility = facilities_by_index.get(index)
                if facility is None:
                    return
                state.select_facility(facility)
            elif kind == "layer_feature":
                layer_id = str(args.get("layerId", ""))
                if layer_id not in ("population", "accessibility", "priority"):
                    return
                properties = args.get("properties")
                if not isinstance(properties, dict):
                    return
                state.select_feature({"kind": "layer_feature", "layer_id": layer_id, "properties": properties})
            else:
                return
            render_detail.refresh()
            js("window.HRWorkspace && HRWorkspace.showDetail(true);")

        def handle_map_view(event: GenericEventArguments) -> None:
            args = cast(dict[str, Any], event.args or {})
            center = args.get("center")
            zoom = args.get("zoom")
            bounds = args.get("bounds")
            state.update_map_view(
                center=(float(center[0]), float(center[1])) if isinstance(center, list) and len(center) >= 2 else None,
                zoom=float(zoom) if isinstance(zoom, (int, float)) else None,
                bounds=cast(dict[str, float] | None, bounds) if isinstance(bounds, dict) else None,
            )

        def handle_open_indicator(event: GenericEventArguments) -> None:
            args = cast(dict[str, Any], event.args or {})
            condition_id = args.get("conditionId")
            if isinstance(condition_id, str) and condition_id:
                state.active_filters.update(
                    burden_level="country",
                    burden_classification="all",
                    burden_condition=condition_id,
                )
            asyncio.create_task(open_tool("burden"))

        # ---- Persistent UI -------------------------------------------------------------
        with root:
            with ui.element("header").classes("app-topbar"):
                render_brand_lockup()
                render_global_search()
                with ui.element("div").classes("topbar-actions"):
                    if bundle is not None:
                        ui.label(bundle.classification_label).props(f'aria-label="Data classification: {bundle.classification_label}"').classes("hmap-badge " + classification_badge_class(bundle.classification_kind) + " topbar-classification")
                    if areas and selected_area is not None:
                        area_options = {a.study_area_id: f"{a.administrative_region or a.country_name} ({a.study_area_id})" for a in areas}
                        with ui.element("div").classes("topbar-area"):
                            ui.select(
                                options=area_options,
                                value=selected_area.study_area_id,
                                on_change=lambda e: (ui.navigate.to(_map_url(str(e.value), threshold_minutes, solution_id, state.active_tool if state.panel_open else None)) if e.value and str(e.value) != selected_id else None),
                            ).props("dense outlined aria-label=\"Select study area\"").classes("hmap-area-select")
                    render_user_menu(principal)
            with ui.element("div").classes("ws-body"):
                with ui.element("aside").props('aria-label="Workspace tools"').classes("ws-rail-host"):
                    with ui.element("nav").props('aria-label="Map workspace tools"').classes("ws-rail"):
                        for rail_tool in allowed:
                            if rail_tool.tool_id == "admin":
                                ui.element("div").classes("ws-rail-spacer")
                                ui.element("div").classes("ws-rail-divider")
                            if rail_tool.tool_id == "account" and "admin" not in allowed_ids:
                                ui.element("div").classes("ws-rail-spacer")
                                ui.element("div").classes("ws-rail-divider")
                            active = rail_tool.tool_id == state.active_tool
                            button = ui.button(icon=rail_tool.icon, on_click=lambda _e, tid=rail_tool.tool_id: asyncio.create_task(open_tool(tid))).props(
                                f'flat round unelevated no-caps aria-label="{html.escape(rail_tool.label)}" aria-pressed="{str(active).lower()}" data-tip="{html.escape(rail_tool.label)}" data-tool="{rail_tool.tool_id}" title="{html.escape(rail_tool.label)}"'
                            ).classes("ws-tool ws-tool-" + rail_tool.tool_id + (" ws-active" if active else ""))
                            rail_buttons[rail_tool.tool_id] = button
                with ui.element("section").classes("map-stage ws-map-stage"):
                    if requested_area_missing and selected_area is not None:
                        with ui.element("div").props('role="status"').classes("drawer-alert ws-data-alert"):
                            ui.icon("info").props("aria-hidden=true")
                            ui.label(
                                f"Study area '{study_area_id}' was not found; showing "
                                f"'{selected_area.study_area_id}' instead."
                            )
                    if bundle is not None:
                        if bundle.classification_kind == "synthetic":
                            with ui.element("div").props('role="alert"').classes("drawer-alert ws-data-alert"):
                                ui.icon("science").props("aria-hidden=true")
                                ui.label(
                                    "Synthetic demonstration data — fictional geometry and "
                                    "values for testing only. Not real healthcare evidence."
                                )
                        elif bundle.classification_kind == "mixed":
                            with ui.element("div").props('role="alert"').classes("drawer-alert drawer-alert-danger ws-data-alert"):
                                ui.icon("report_problem").props("aria-hidden=true")
                                ui.label(
                                    "Mixed real and synthetic datasets detected in this study "
                                    "area. Verify individual source provenance before use."
                                )
                        stale_names = [
                            meta.label
                            for meta in bundle.layers.values()
                            if str(getattr(meta.status, "value", meta.status)).lower() == "stale"
                        ]
                        if stale_names:
                            with ui.element("div").props('role="status"').classes("drawer-alert drawer-alert-info ws-data-alert"):
                                ui.icon("schedule").props("aria-hidden=true")
                                ui.label(
                                    "Stale outputs are flagged and not displayed as current: "
                                    + "; ".join(stale_names)
                                    + "."
                                )
                    if bundle is not None and selected_area is not None:
                        ui.html(
                            '<span class="context-dot" aria-hidden="true"></span>'
                            f"<div><strong>{html.escape(region_name)} health intelligence</strong>"
                            f"<small>Modeled access threshold · {threshold_minutes} min</small></div>"
                            '<button type="button" class="map-context-open" onclick="window.HRWorkspace && HRWorkspace.selectArea()">Area details</button>',
                            sanitize=False,
                        ).classes("map-context-pill")
                        if not bundle.has_map_geometry or bundle.center is None:
                            with ui.element("div").classes("map-empty-overlay"):
                                render_empty_state("No displayable map geometry.", "No valid boundary, facility, cell, or solution coordinates are available.")
                        else:
                            map_widget = ui.leaflet(center=bundle.center, zoom=8).classes("hmap-leaflet map-leaflet")
                            configure_basemap(map_widget)
                            ui.html('<span class="hr-map-loading-spinner" aria-hidden="true"></span><span>Loading background map…</span>', sanitize=False).props('role="status" aria-live="polite"').classes("hr-map-tile-loading")
                            ui.html(
                                '<span aria-hidden="true" class="material-icons">cloud_off</span><span><strong>Background map unavailable.</strong> '
                                "Study-area boundaries and available local overlays remain visible. "
                                "Healthcare data has not been inferred from missing map tiles.</span>",
                                sanitize=False,
                            ).props('role="status" aria-live="polite"').classes("hr-map-tile-state")
                            init_js = build_leaflet_init_js(map_widget.id, bundle)
                            map_widget.on("init", lambda _: js(init_js))
                        render_map_controls()
                        with ui.element("section").props('id="map-legend" role="region" aria-label="Map legend"').classes("map-legend-popup"):
                            render_legend()
                        render_panel()
                        render_detail()
                    else:
                        render_map_controls()
                        with ui.element("div").classes("map-empty-overlay"):
                            render_empty_state("Map unavailable.", load_error or "Configure and validate an authorized study area to explore healthcare intelligence.")
                        render_panel()
                        render_detail()
            render_dialog()

        # ---- Browser-to-server state bridge -------------------------------------------
        ui.on("hr_feature_selected", handle_feature_selected)
        ui.on("hr_map_view_changed", handle_map_view, throttle=0.25, leading_events=True, trailing_events=True)
        ui.on("hr_open_indicator", handle_open_indicator)
        if state.active_tool == "planning":
            ui.timer(0.25, lambda: asyncio.create_task(load_planning_inputs()), once=True)

        base_search = _search_items(cast(tuple[object, ...], areas), selected_area, bundle, threshold_minutes)
        config: dict[str, object] = {
            "classification": bundle.classification_label if bundle is not None else "Unavailable",
            "search": _tool_search_items(base_search, state.active_tool),
            "facilities": _facility_payload(bundle),
        }
        ui.add_body_html('<script type="application/json" id="hr-workspace-config">' + json_for_map(config) + "</script>")
