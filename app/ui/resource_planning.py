"""NiceGUI Resource Planning workspace."""

import asyncio
import json
import locale
import logging
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlencode

from nicegui import ui
from nicegui.events import ValueChangeEventArguments
from pydantic import ValidationError

from app.api.schemas import (
    OptimizationBaselineMetadata,
    OptimizationCandidateSetMetadata,
    OptimizationInputsResponse,
    OptimizationScenarioRequest,
)
from app.domain.study_area import StudyArea
from app.optimization.schemas import MCLPSolution
from app.ui.components import render_brand_lockup, render_empty_state, render_page_heading
from app.ui.copy import WORKSPACE_NAVIGATION_GROUPS
from app.ui.resource_planning_service import (
    ResourcePlanningApiError,
    compatible_baselines,
    compatible_candidate_sets,
    compatible_routing_relations,
    get_data_classification,
    get_optimization_inputs,
    get_study_areas,
    json_for_map,
    load_resource_map_data,
    make_scenario_request,
    retrieve_solution,
    selected_site_feature_collection,
    solve_scenario,
    validate_scenario,
)
from app.ui.theme import apply_theme

logger = logging.getLogger(__name__)
SOLUTION_ID_PATTERN = re.compile(r"^[0-9a-f]{24}$")


@dataclass
class ResourcePlanningState:
    study_areas: list[StudyArea] = field(default_factory=list)
    inputs_by_area: dict[str, OptimizationInputsResponse] = field(default_factory=dict)
    data_classification_by_area: dict[str, str] = field(default_factory=dict)
    selected_solution: MCLPSolution | None = None
    loading: bool = False
    running: bool = False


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

                        active = label == "Resource Planning"
                        with (
                            ui.link(target=route)
                            .props(
                                f'aria-label="{label}"' + (' aria-current="page"' if active else "")
                            )
                            .classes(
                                "workspace-nav-link"
                                + (" workspace-nav-link-active" if active else "")
                            )
                        ):
                            ui.icon(icon).classes("workspace-nav-icon").props("aria-hidden=true")
                            ui.label(label).classes("workspace-nav-label")


def _format_number(value: float) -> str:
    return locale.format_string("%.1f", value, grouping=True)


def _format_percentage(value: float) -> str:
    return locale.format_string("%.2f", value, grouping=True) + "%"


def _render_limitations() -> None:
    with (
        ui.element("section")
        .props('aria-labelledby="resource-limitations-heading"')
        .classes("resource-limitations")
    ):
        with (
            ui.element("h2")
            .props('id="resource-limitations-heading"')
            .classes("resource-section-heading")
        ):
            ui.label("Limitations and human review")
        for limitation in (
            (
                "Selected sites are hypothetical planning candidates, not confirmed "
                "operational clinics."
            ),
            "Modeled population is an estimate, not ground truth.",
            (
                "OpenStreetMap facility data may be incomplete; missing mapped facilities "
                "do not prove absence of healthcare."
            ),
            (
                "No verified facility capacity, staffing, land availability, or operating "
                "conditions are available."
            ),
            "Results require human review and field validation.",
            "HealthReach AI is not a clinical decision or diagnostic system.",
        ):
            with ui.element("p").classes("resource-limitation-item"):
                ui.label(limitation)


def _map_layer_expression(
    feature_collection: dict[str, object],
    color: str,
    radius: int,
    tooltip: str,
) -> str:
    encoded = json_for_map(feature_collection)
    safe_tooltip = json.dumps(tooltip)
    return (
        "L.geoJSON("
        + encoded
        + ", {pointToLayer: function(feature, latlng) { "
        + f"return L.circleMarker(latlng, {{radius: {radius}, color: '{color}', "
        + f"fillColor: '{color}', fillOpacity: 0.95, weight: 2}}); "
        + "}, onEachFeature: function(feature, layer) { "
        + f"layer.bindTooltip({safe_tooltip});"
        + "}})"
    )


def _render_solution_map(
    study_area_id: str,
    solution: MCLPSolution,
    map_data: Any,
) -> None:
    with ui.element("section").classes("resource-map-panel"):
        with ui.element("h2").classes("resource-section-heading"):
            ui.label("Study-area map")
        ui.label(
            "Mapped facilities and selected hypothetical sites are separate map layers."
        ).classes("resource-supporting-copy")
        if map_data.center is None:
            render_empty_state(
                "Map unavailable.",
                "No valid boundary or location coordinates are available for this solution.",
            )
            return

        map_widget = ui.leaflet(center=map_data.center, zoom=8).classes("resource-map")
        map_widget.run_map_method("scrollWheelZoom.disable")
        if map_data.boundary is not None:
            map_widget.generic_layer(
                name="geoJSON",
                args=[
                    map_data.boundary,
                    {
                        "style": {
                            "color": "#134E4A",
                            "weight": 2,
                            "fillOpacity": 0.02,
                        },
                    },
                ],
            )

        if map_data.mapped_facility_count:
            facility_expression = _map_layer_expression(
                map_data.mapped_facilities,
                "#2563EB",
                5,
                "Existing mapped healthcare facility",
            )
            map_widget.on(
                "init",
                lambda _: map_widget.run_map_method(":addLayer", facility_expression),
            )

        selected_sites = tuple(
            (site.candidate_id, site.longitude, site.latitude) for site in solution.selected_sites
        )
        selected_features = selected_site_feature_collection(selected_sites)
        if selected_sites:
            site_expression = _map_layer_expression(
                selected_features,
                "#D97706",
                8,
                "Hypothetical selected site",
            )
            map_widget.on(
                "init",
                lambda _: map_widget.run_map_method(":addLayer", site_expression),
            )

        with ui.row().classes("resource-map-legend"):
            if map_data.boundary is not None:
                with ui.row().classes("resource-legend-item"):
                    ui.element("span").classes("resource-legend-boundary")
                    ui.label("Study-area boundary").classes("resource-supporting-copy")
            if map_data.mapped_facility_count:
                with ui.row().classes("resource-legend-item"):
                    ui.element("span").classes("resource-legend-facility")
                    ui.label(
                        "Existing mapped healthcare facilities "
                        f"({', '.join(map_data.facility_types) or 'type unavailable'}; "
                        f"{map_data.mapped_facility_count})"
                    ).classes("resource-supporting-copy")
            else:
                ui.label(
                    "Mapped facility coordinates are unavailable; this does not prove that "
                    "healthcare facilities are absent."
                ).classes("resource-map-note")
            if selected_sites:
                with ui.row().classes("resource-legend-item"):
                    ui.element("span").classes("resource-legend-candidate")
                    ui.label(f"Hypothetical selected site ({len(selected_sites)})").classes(
                        "resource-supporting-copy"
                    )
        if map_data.boundary is None:
            ui.label(
                f"The study-area boundary is unavailable for {study_area_id}; selected "
                "site coordinates are shown where possible."
            ).classes("resource-map-note")


def _render_solution(
    container: Any,
    study_area_id: str,
    solution: MCLPSolution,
    map_data: Any,
) -> None:
    container.clear()
    container.set_visibility(True)
    with container:
        with ui.element("section").classes("resource-results-section"):
            with ui.element("div").classes("resource-results-header"):
                with ui.element("div"):
                    with ui.element("h2").classes("resource-section-heading"):
                        ui.label("Optimization results")
                    ui.label(
                        "Marginal coverage is newly covered population beyond the "
                        "selected baseline."
                    ).classes("resource-supporting-copy")
                ui.label(f"Solver: {solution.solver_status}").classes(
                    "resource-status resource-status-success"
                )

            with ui.element("div").classes("resource-result-grid"):
                for label, result_value, note in (
                    (
                        "Hypothetical sites selected",
                        str(solution.selected_site_count),
                        f"Limit: p = {solution.p}",
                    ),
                    (
                        "Baseline modeled population",
                        _format_number(solution.baseline_modeled_population),
                        "Denominator for coverage percentages",
                    ),
                    (
                        "Baseline-covered modeled population",
                        _format_number(solution.baseline_covered_population),
                        "Covered before hypothetical sites are added",
                    ),
                    (
                        "Newly covered modeled population",
                        _format_number(solution.newly_covered_population),
                        "Marginal gain; baseline-covered cells excluded",
                    ),
                    (
                        "Total modeled population covered",
                        _format_number(solution.total_covered_population_after_optimization),
                        "Baseline coverage plus marginal gain",
                    ),
                ):
                    with ui.element("section").classes("resource-result-card"):
                        ui.label(label).classes("resource-supporting-copy")
                        ui.label(result_value).classes("resource-result-value")
                        ui.label(note).classes("resource-result-note")

            with ui.element("section").classes("resource-coverage-summary"):
                with ui.element("h3").classes("resource-subheading"):
                    ui.label("Coverage percentages")
                for label, percentage_value in (
                    (
                        "Baseline covered",
                        solution.baseline_coverage_percent_of_modeled_population,
                    ),
                    (
                        "New coverage gain",
                        solution.newly_covered_percent_of_modeled_population,
                    ),
                    (
                        "Total after optimization",
                        solution.total_coverage_percent_of_modeled_population,
                    ),
                ):
                    with ui.element("div").classes("resource-coverage-row"):
                        ui.label(label).classes("resource-supporting-copy")
                        ui.label(
                            f"{_format_percentage(percentage_value)} of baseline modeled population"
                        ).classes("resource-coverage-value")

            with ui.element("div").classes("resource-scenario-meta"):
                for label, meta_value in (
                    (
                        "Travel-time threshold",
                        f"{_format_number(solution.threshold_seconds)} seconds",
                    ),
                    ("Solution ID", solution.solution_id),
                    ("Baseline ID", solution.baseline_id),
                    ("Candidate set ID", solution.candidate_set_id),
                    ("Routing relation ID", solution.routing_relation_id),
                    ("Solver objective", _format_number(solution.objective_value)),
                ):
                    with ui.element("div").classes("resource-meta-row"):
                        ui.label(label).classes("resource-supporting-copy")
                        ui.label(meta_value).classes("resource-meta-value")

            with ui.element("section").classes("resource-selected-sites"):
                with ui.element("h3").classes("resource-subheading"):
                    ui.label("Selected hypothetical sites")
                if solution.selected_sites:
                    for site in solution.selected_sites:
                        with ui.element("div").classes("resource-site-row"):
                            ui.label(site.candidate_id).classes("resource-meta-value")
                            ui.label(
                                f"Longitude {site.longitude:.6f}, latitude {site.latitude:.6f}"
                            ).classes("resource-supporting-copy")
                else:
                    ui.label(
                        "No candidate site adds newly covered modeled population at this "
                        "threshold; the solver selected none."
                    ).classes("resource-supporting-copy")

        if map_data is None:
            with ui.element("section").classes("resource-map-panel"):
                ui.label("Map unavailable.").classes("resource-section-heading")
                ui.label(
                    "The saved coverage results remain available, but map geometry could "
                    "not be loaded."
                ).classes("resource-supporting-copy")
        else:
            _render_solution_map(study_area_id, solution, map_data)


def _selected_baseline(
    inputs: OptimizationInputsResponse | None,
    baseline_id: object,
) -> OptimizationBaselineMetadata | None:
    if inputs is None or not isinstance(baseline_id, str):
        return None
    return next(
        (
            baseline
            for baseline in compatible_baselines(inputs)
            if baseline.baseline_id == baseline_id
        ),
        None,
    )


def _selected_candidate_set(
    baseline: OptimizationBaselineMetadata | None,
    candidate_set_id: object,
) -> OptimizationCandidateSetMetadata | None:
    if baseline is None or not isinstance(candidate_set_id, str):
        return None
    return next(
        (
            candidate
            for candidate in compatible_candidate_sets(baseline)
            if candidate.candidate_set_id == candidate_set_id
        ),
        None,
    )


def register_resource_planning_page() -> None:
    """Register the responsive optimization workspace."""

    @ui.page("/resource-planning")
    def resource_planning_page(
        study_area_id: str | None = None,
        solution_id: str | None = None,
    ) -> None:
        apply_theme()
        state = ResourcePlanningState()
        navigation_toggled = False
        layout = ui.element("div").classes("workspace-shell")

        def toggle_navigation() -> None:
            nonlocal navigation_toggled
            navigation_toggled = not navigation_toggled
            if navigation_toggled:
                layout.classes(add="navigation-toggled")
            else:
                layout.classes(remove="navigation-toggled")

        with layout:
            _render_navigation(toggle_navigation)
            with ui.element("div").classes("workspace-main"):
                with ui.element("header").classes("workspace-topbar"):
                    with ui.element("div").classes("workspace-topbar-start"):
                        ui.button(
                            "Menu",
                            icon="menu",
                            on_click=toggle_navigation,
                        ).props('aria-controls="workspace-sidebar" flat').classes(
                            "workspace-topbar-button"
                        )
                        ui.label("Resource Planning").classes("mobile-brand")
                        with (
                            ui.element("nav")
                            .props('aria-label="Breadcrumb"')
                            .classes("breadcrumbs")
                        ):
                            ui.label("Planning")
                            ui.icon("chevron_right").props("aria-hidden=true")
                            ui.label("Resource Planning").classes("breadcrumb-current")

                with ui.element("main").classes("workspace-content resource-planning-content"):
                    render_page_heading(
                        "Resource Planning",
                        "Evaluate hypothetical candidate locations against a validated "
                        "baseline and documented travel-time assumptions.",
                    )

                    with ui.element("section").classes("resource-input-panel"):
                        with ui.element("h2").classes("resource-section-heading"):
                            ui.label("Optimization inputs")
                        ui.label(
                            "Only compatible baselines, candidate sets, and fully routed "
                            "relations can be selected."
                        ).classes("resource-supporting-copy")
                        with ui.element("div").classes("resource-input-grid"):
                            area_select = (
                                ui.select(
                                    {},
                                    label="Study area",
                                )
                                .props("dense outlined")
                                .classes("resource-control")
                            )
                            baseline_select = (
                                ui.select(
                                    {},
                                    label="Compatible baseline",
                                )
                                .props("dense outlined")
                                .classes("resource-control")
                            )
                            candidate_select = (
                                ui.select(
                                    {},
                                    label="Compatible candidate set",
                                )
                                .props("dense outlined")
                                .classes("resource-control")
                            )
                            routing_select = (
                                ui.select(
                                    {},
                                    label="Complete routing relation",
                                )
                                .props("dense outlined")
                                .classes("resource-control")
                            )

                        with ui.element("div").classes("resource-provenance"):
                            ui.label("Selected input provenance").classes("resource-subheading")
                            provenance_text = ui.label(
                                "Select a study area and compatible artifacts."
                            ).classes("resource-provenance-copy")
                            compatibility_text = ui.label("").classes("resource-supporting-copy")

                    with ui.element("section").classes("resource-scenario-panel"):
                        with ui.element("h2").classes("resource-section-heading"):
                            ui.label("Scenario")
                        with ui.element("div").classes("resource-scenario-controls"):
                            p_input = (
                                ui.number(
                                    "Number of hypothetical sites",
                                    value=1,
                                    min=1,
                                    step=1,
                                    precision=0,
                                )
                                .props("dense outlined")
                                .classes("resource-control")
                            )
                            threshold_input = (
                                ui.number(
                                    "Maximum travel-time threshold (seconds)",
                                    value=0,
                                    min=0,
                                    step=1,
                                    precision=2,
                                )
                                .props("dense outlined")
                                .classes("resource-control")
                            )
                            threshold_hint = ui.label(
                                "Choose a compatible candidate set to see its minimum threshold."
                            ).classes("resource-supporting-copy")

                        with ui.row().classes("resource-actions"):
                            validate_button = (
                                ui.button(
                                    "Validate scenario",
                                    icon="fact_check",
                                )
                                .props("outline no-caps")
                                .classes("resource-secondary-button")
                            )
                            run_button = (
                                ui.button(
                                    "Run Optimization",
                                    icon="play_arrow",
                                )
                                .props("unelevated no-caps")
                                .classes("action-primary-button")
                            )
                            progress_spinner = ui.spinner(size="sm", color="primary")
                            progress_spinner.set_visibility(False)
                        status_text = ui.label(
                            "Loading configured study areas and optimization inputs."
                        ).classes("resource-status-text")
                        error_text = ui.label("").classes("resource-error")
                        error_text.set_visibility(False)

                    with ui.element("section").classes("resource-saved-solution-panel"):
                        with ui.element("h2").classes("resource-section-heading"):
                            ui.label("Open a persisted solution")
                        ui.label(
                            "No solution-history listing is available. Enter a solution ID "
                            "or use the ID in the page URL to retrieve one."
                        ).classes("resource-supporting-copy")
                        with ui.row().classes("resource-saved-solution-controls"):
                            solution_id_input = (
                                ui.input(
                                    "Solution ID",
                                    value=solution_id or "",
                                )
                                .props("dense outlined")
                                .classes("resource-solution-id-input")
                            )
                            load_solution_button = (
                                ui.button(
                                    "Load saved solution",
                                    icon="folder_open",
                                )
                                .props("outline no-caps")
                                .classes("resource-secondary-button")
                            )

                    result_container = ui.column().classes("resource-results-container")
                    result_container.set_visibility(False)
                    _render_limitations()

        area_select.disable()
        baseline_select.disable()
        candidate_select.disable()
        routing_select.disable()
        validate_button.disable()
        run_button.disable()

        def show_error(message: str) -> None:
            error_text.set_text(message)
            error_text.set_visibility(True)
            status_text.set_text("The request needs attention.")

        def clear_error() -> None:
            error_text.set_text("")
            error_text.set_visibility(False)

        def active_area_id() -> str | None:
            selected = area_select.value
            return selected if isinstance(selected, str) else None

        def active_inputs() -> OptimizationInputsResponse | None:
            selected = active_area_id()
            return state.inputs_by_area.get(selected) if selected else None

        def active_baseline() -> OptimizationBaselineMetadata | None:
            return _selected_baseline(active_inputs(), baseline_select.value)

        def active_candidate_set() -> OptimizationCandidateSetMetadata | None:
            return _selected_candidate_set(active_baseline(), candidate_select.value)

        def update_action_availability() -> None:
            enabled = (
                active_area_id() is not None
                and active_baseline() is not None
                and active_candidate_set() is not None
                and any(
                    route.routing_relation_id == routing_select.value
                    for route in compatible_routing_relations(active_candidate_set())
                )
                and not state.loading
                and not state.running
            )
            validate_button.enable() if enabled else validate_button.disable()
            run_button.enable() if enabled else run_button.disable()

        def update_provenance() -> None:
            inputs = active_inputs()
            baseline = active_baseline()
            candidate_set = active_candidate_set()
            route = next(
                (
                    item
                    for item in compatible_routing_relations(candidate_set)
                    if item.routing_relation_id == routing_select.value
                ),
                None,
            )
            if inputs is None or baseline is None or candidate_set is None or route is None:
                provenance_text.set_text(
                    "No compatible provenance is available for the current selection."
                )
                compatibility_text.set_text(
                    "Incompatible or incomplete artifacts are unavailable for selection."
                )
                update_action_availability()
                return

            study_area_classification = state.data_classification_by_area.get(
                active_area_id() or "",
                "classification unavailable",
            )
            provenance_text.set_text(
                "\n".join(
                    (
                        f"Study area: {inputs.study_area.study_area_id} "
                        f"({inputs.study_area.data_availability}; "
                        f"{study_area_classification} data)",
                        f"Baseline: {baseline.baseline_id} · "
                        f"{baseline.data_classification or 'classification unavailable'} · "
                        f"{baseline.selected_mapped_facility_count or 0} mapped facilities",
                        f"Baseline captured: {baseline.captured_at or 'not recorded'}",
                        f"Candidate set: {candidate_set.candidate_set_id} · "
                        f"{candidate_set.eligible_candidate_count or 0} eligible of "
                        f"{candidate_set.candidate_count or 0}",
                        f"Routing relation: {route.routing_relation_id} · "
                        f"{route.reachable_pair_count or 0} reachable pairs · "
                        f"{route.algorithm_version or 'algorithm metadata unavailable'}",
                        "Source checksum prefixes: "
                        + (
                            ", ".join(
                                sorted(
                                    checksum[:12]
                                    for checksum in baseline.dataset_checksums.values()
                                )
                            )
                            or "none recorded"
                        ),
                    )
                )
            )
            incompatible_baselines = sum(not item.compatible for item in inputs.baselines)
            incompatible_candidates = sum(not item.compatible for item in baseline.candidate_sets)
            incompatible_routes = sum(
                not item.compatible for item in candidate_set.routing_relations
            )
            compatibility_text.set_text(
                f"Compatible inputs selected. Not selectable: {incompatible_baselines} "
                f"baseline(s), {incompatible_candidates} candidate set(s), "
                f"{incompatible_routes} routing relation(s)."
            )
            minimum_threshold = candidate_set.minimum_compatible_threshold_seconds
            if minimum_threshold is not None:
                threshold_input.min = minimum_threshold
                if threshold_input.value is None or threshold_input.value < minimum_threshold:
                    threshold_input.value = minimum_threshold
                threshold_input.update()
                threshold_hint.set_text(
                    f"Minimum supported threshold: {minimum_threshold:g} seconds."
                )
            update_action_availability()

        def update_routing_options(preferred_id: str | None = None) -> None:
            candidate_set = active_candidate_set()
            routes = compatible_routing_relations(candidate_set)
            route_options = {
                route.routing_relation_id: (
                    f"{route.routing_relation_id} · {route.reachable_pair_count or 0} "
                    "reachable pairs"
                )
                for route in routes
            }
            selected = (
                preferred_id if preferred_id in route_options else next(iter(route_options), None)
            )
            routing_select.set_options(route_options, value=selected)
            routing_select.enable() if route_options else routing_select.disable()
            update_provenance()

        def update_candidate_options(preferred_id: str | None = None) -> None:
            baseline = active_baseline()
            candidates = compatible_candidate_sets(baseline)
            candidate_options = {
                item.candidate_set_id: (
                    f"{item.candidate_set_id} · {item.eligible_candidate_count or 0} "
                    f"eligible · minimum {item.minimum_compatible_threshold_seconds:g} s"
                )
                for item in candidates
                if item.minimum_compatible_threshold_seconds is not None
            }
            selected = (
                preferred_id
                if preferred_id in candidate_options
                else next(iter(candidate_options), None)
            )
            candidate_select.set_options(candidate_options, value=selected)
            candidate_select.enable() if candidate_options else candidate_select.disable()
            update_routing_options()

        def update_baseline_options(preferred_id: str | None = None) -> None:
            inputs = active_inputs()
            baselines = compatible_baselines(inputs) if inputs is not None else ()
            baseline_options = {
                baseline.baseline_id: (
                    f"{baseline.baseline_label or baseline.baseline_id} · "
                    f"{baseline.data_classification or 'classification unavailable'}"
                )
                for baseline in baselines
            }
            selected = (
                preferred_id
                if preferred_id in baseline_options
                else next(iter(baseline_options), None)
            )
            baseline_select.set_options(baseline_options, value=selected)
            baseline_select.enable() if baseline_options else baseline_select.disable()
            update_candidate_options()

        async def change_area(event: ValueChangeEventArguments[Any]) -> None:
            selected = event.value
            if not isinstance(selected, str):
                return
            state.selected_solution = None
            result_container.clear()
            result_container.set_visibility(False)
            clear_error()
            update_baseline_options()
            status_text.set_text("Study area selected. Compatible inputs are shown above.")

        def change_baseline(_: ValueChangeEventArguments[Any]) -> None:
            update_candidate_options()

        def change_candidate(_: ValueChangeEventArguments[Any]) -> None:
            update_routing_options()

        def change_routing(_: ValueChangeEventArguments[Any]) -> None:
            update_provenance()

        area_select.on_value_change(change_area)
        baseline_select.on_value_change(change_baseline)
        candidate_select.on_value_change(change_candidate)
        routing_select.on_value_change(change_routing)

        async def load_initial_inputs() -> None:
            state.loading = True
            progress_spinner.set_visibility(True)
            clear_error()
            try:
                state.study_areas = await get_study_areas()
                failed_areas: list[str] = []
                for area in state.study_areas:
                    try:
                        state.inputs_by_area[area.study_area_id] = await get_optimization_inputs(
                            area.study_area_id
                        )
                    except (ResourcePlanningApiError, ValidationError):
                        logger.exception(
                            "Resource Planning inputs could not be loaded for study area %s",
                            area.study_area_id,
                        )
                        failed_areas.append(area.study_area_id)
                    try:
                        state.data_classification_by_area[
                            area.study_area_id
                        ] = await get_data_classification(area.study_area_id)
                    except (ResourcePlanningApiError, ValidationError):
                        logger.exception(
                            "Resource Planning data classification could not be loaded "
                            "for study area %s",
                            area.study_area_id,
                        )
                        state.data_classification_by_area[area.study_area_id] = (
                            "classification unavailable"
                        )

                area_options: dict[str, str] = {}
                for area in state.study_areas:
                    classification = state.data_classification_by_area.get(
                        area.study_area_id,
                        "classification unavailable",
                    )
                    area_options[area.study_area_id] = (
                        f"{area.administrative_region or area.country_name} · "
                        f"{area.study_area_id} · {classification} · "
                        f"{area.data_availability.value}"
                    )
                selected_area = study_area_id if study_area_id in area_options else None
                area_select.set_options(area_options, value=selected_area)
                area_select.enable() if area_options else area_select.disable()
                update_baseline_options()
                if not state.study_areas:
                    status_text.set_text("No configured study areas are available.")
                elif failed_areas:
                    status_text.set_text(
                        f"Inputs could not be loaded for {len(failed_areas)} study area(s). "
                        "Their artifacts are not selectable."
                    )
                elif selected_area is None:
                    status_text.set_text(
                        "Choose a study area to continue. Real and synthetic data are "
                        "identified from the data catalog."
                    )
                else:
                    status_text.set_text(
                        "Select compatible inputs. Solver execution requires an explicit action."
                    )

                if solution_id is not None:
                    if selected_area is None:
                        raise ResourcePlanningApiError(
                            404,
                            "study_area_not_found",
                            "Select a study area before loading a saved solution.",
                        )
                    await load_persisted_solution(selected_area, solution_id)
            except (ResourcePlanningApiError, ValidationError) as error:
                logger.exception("Resource Planning inputs could not be loaded")
                show_error(
                    error.message
                    if isinstance(error, ResourcePlanningApiError)
                    else "The study-area service returned invalid metadata."
                )
            finally:
                state.loading = False
                progress_spinner.set_visibility(False)
                update_action_availability()

        async def load_persisted_solution(
            selected_area: str,
            selected_solution_id: str,
        ) -> None:
            if SOLUTION_ID_PATTERN.fullmatch(selected_solution_id) is None:
                show_error("Solution ID must contain 24 lowercase hexadecimal characters.")
                return
            state.running = True
            update_action_availability()
            status_text.set_text("Checking persisted solution integrity and provenance.")
            try:
                solution = await retrieve_solution(selected_area, selected_solution_id)
                state.selected_solution = solution
                source_baseline = _selected_baseline(
                    state.inputs_by_area.get(selected_area),
                    solution.baseline_id,
                )
                facility_types = (
                    tuple(source_baseline.facility_types) if source_baseline is not None else ()
                )
                update_baseline_options(solution.baseline_id)
                update_candidate_options(solution.candidate_set_id)
                update_routing_options(solution.routing_relation_id)
                p_input.value = solution.p
                threshold_input.value = solution.threshold_seconds
                p_input.update()
                threshold_input.update()
                map_data = await asyncio.to_thread(
                    load_resource_map_data,
                    selected_area,
                    tuple((site.latitude, site.longitude) for site in solution.selected_sites),
                    facility_types,
                )
                _render_solution(result_container, selected_area, solution, map_data)
                status_text.set_text(
                    "Persisted solution loaded and its source provenance was revalidated."
                )
                solution_id_input.value = solution.solution_id
                solution_id_input.update()
            except ResourcePlanningApiError as error:
                show_error(error.message)
            except Exception:
                logger.exception("Persisted Resource Planning solution could not be loaded")
                show_error(
                    "The persisted solution or its map could not be loaded. "
                    "Coverage results may be unavailable."
                )
            finally:
                state.running = False
                progress_spinner.set_visibility(False)
                update_action_availability()

        async def validate_current_scenario() -> OptimizationScenarioRequest | None:
            area_id = active_area_id()
            baseline = active_baseline()
            candidate_set = active_candidate_set()
            selected_route = routing_select.value
            if (
                area_id is None
                or baseline is None
                or candidate_set is None
                or not isinstance(selected_route, str)
            ):
                show_error("Select a compatible baseline, candidate set, and routing relation.")
                return None
            minimum = candidate_set.minimum_compatible_threshold_seconds
            if minimum is None:
                show_error("This candidate set has no validated minimum routing threshold.")
                return None
            try:
                request = make_scenario_request(
                    area_id,
                    baseline.baseline_id,
                    candidate_set.candidate_set_id,
                    selected_route,
                    p_input.value,
                    threshold_input.value,
                    minimum,
                )
                response = await validate_scenario(request)
            except (ValueError, ResourcePlanningApiError) as error:
                show_error(
                    error.message if isinstance(error, ResourcePlanningApiError) else str(error)
                )
                return None
            clear_error()
            status_text.set_text(
                f"Scenario valid: {response.eligible_candidate_count} eligible candidate(s), "
                f"{response.routing_demand_count} routed demand cell(s)."
            )
            return request

        async def validate_clicked() -> None:
            if state.running or state.loading:
                return
            state.running = True
            progress_spinner.set_visibility(True)
            validate_button.disable()
            run_button.disable()
            status_text.set_text("Validating scenario inputs against the API.")
            try:
                await validate_current_scenario()
            finally:
                state.running = False
                progress_spinner.set_visibility(False)
                update_action_availability()

        async def run_optimization() -> None:
            if state.running or state.loading:
                return
            state.running = True
            progress_spinner.set_visibility(True)
            validate_button.disable()
            run_button.disable()
            clear_error()
            status_text.set_text("Validating scenario before solver execution.")
            try:
                request = await validate_current_scenario()
                if request is None:
                    return
                status_text.set_text(
                    "Scenario validated. Solving and saving the optimization result."
                )
                result = await solve_scenario(request)
                solution = await retrieve_solution(request.study_area_id, result.solution_id)
                state.selected_solution = solution
                url = "/resource-planning?" + urlencode(
                    {
                        "study_area_id": request.study_area_id,
                        "solution_id": solution.solution_id,
                    }
                )
                ui.navigate.to(url)
            except ResourcePlanningApiError as error:
                show_error(error.message)
            except Exception:
                logger.exception("Resource Planning optimization request failed")
                show_error(
                    "The optimization request could not be completed. "
                    "Review the inputs and try again."
                )
            finally:
                state.running = False
                progress_spinner.set_visibility(False)
                update_action_availability()

        def load_solution_clicked() -> None:
            selected_area = active_area_id()
            selected_solution_id = str(solution_id_input.value or "").strip()
            if selected_area is None:
                show_error("Select a study area before loading a persisted solution.")
                return
            if SOLUTION_ID_PATTERN.fullmatch(selected_solution_id) is None:
                show_error("Solution ID must contain 24 lowercase hexadecimal characters.")
                return
            ui.navigate.to(
                "/resource-planning?"
                + urlencode(
                    {
                        "study_area_id": selected_area,
                        "solution_id": selected_solution_id,
                    }
                )
            )

        validate_button.on_click(validate_clicked)
        run_button.on_click(run_optimization)
        load_solution_button.on_click(load_solution_clicked)
        ui.timer(0.1, load_initial_inputs, once=True)
