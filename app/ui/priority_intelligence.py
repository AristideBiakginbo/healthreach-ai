"""NiceGUI Health Priority Intelligence workspace (/health-priority)."""

from __future__ import annotations

import logging
from collections.abc import Callable
from urllib.parse import urlencode

from nicegui import ui

from app.config import get_settings
from app.data_engineering.catalog import list_catalog, list_study_areas
from app.domain.study_area import StudyArea
from app.geospatial.evidence import load_accessibility_evidence
from app.priority.engine import analyze_priority_sensitivity, compute_health_priority
from app.priority.schemas import (
    DimensionStatus,
    HealthPriorityRequest,
    HealthPriorityResult,
    PriorityWeights,
)
from app.ui.accessibility_view import render_accessibility_context
from app.ui.components import render_empty_state, render_page_heading
from app.ui.shell import render_app_navigation
from app.ui.study_area_selection import (
    select_default_study_area,
    study_area_classification_label,
)
from app.ui.theme import apply_theme

logger = logging.getLogger(__name__)

_DIM_BADGE: dict[DimensionStatus, tuple[str, str]] = {
    DimensionStatus.AVAILABLE: ("Available", "hmap-badge-ok"),
    DimensionStatus.STALE: ("Stale", "hmap-badge-warn"),
    DimensionStatus.UNAVAILABLE: ("Unavailable", "hmap-badge-muted"),
    DimensionStatus.INSUFFICIENT_DATA: ("Insufficient data", "hmap-badge-danger"),
}


def _priority_url(
    study_area_id: str,
    threshold: int,
    allow_partial: bool,
    weights: PriorityWeights,
) -> str:
    params = {
        "study_area_id": study_area_id,
        "threshold": str(threshold),
        "allow_partial": "1" if allow_partial else "0",
        "w_burden": f"{weights.health_burden:.2f}",
        "w_exposure": f"{weights.population_exposure:.2f}",
        "w_access": f"{weights.accessibility_gap:.2f}",
        "w_capacity": f"{weights.capacity_deficit:.2f}",
    }
    return f"/health-priority?{urlencode(params)}"


def _render_navigation(toggle_navigation: Callable[[], None]) -> None:
    """Render the shared compact workspace navigation."""
    render_app_navigation(toggle_navigation)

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
    return selected or min(
        areas,
        key=lambda area: (area.study_area_id.casefold(), area.study_area_id),
    )


def register_health_priority_page() -> None:
    """Register the /health-priority NiceGUI workspace page."""

    @ui.page("/health-priority")
    def health_priority_page(
        study_area_id: str | None = None,
        threshold: int = 30,
        allow_partial: str = "1",
        w_burden: float = 0.30,
        w_exposure: float = 0.20,
        w_access: float = 0.35,
        w_capacity: float = 0.15,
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
            logger.exception("Could not read study areas for /health-priority")
            areas = ()

        selected_area = _select_study_area(areas, study_area_id)
        allow_partial_bool = allow_partial != "0"
        try:
            weights = PriorityWeights(
                health_burden=w_burden,
                population_exposure=w_exposure,
                accessibility_gap=w_access,
                capacity_deficit=w_capacity,
            )
        except ValueError:
            weights = PriorityWeights()

        result: HealthPriorityResult | None = None
        sensitivity = None
        accessibility_evidence = None
        if selected_area is not None:
            try:
                request = HealthPriorityRequest(
                    study_area_id=selected_area.study_area_id,
                    threshold_minutes=threshold if threshold > 0 else 30,
                    allow_partial=allow_partial_bool,
                    weights=weights,
                )
                result = compute_health_priority(request)
                sensitivity = analyze_priority_sensitivity(request)
                accessibility_evidence = load_accessibility_evidence(
                    selected_area.study_area_id
                )
            except Exception:
                logger.exception("Priority calculation failed for %s", selected_area.study_area_id)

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
                            ui.label("Health Priority").classes("breadcrumb-current")
                    with ui.element("div").classes("workspace-topbar-end"):
                        if selected_area is not None:
                            records = tuple(list_catalog(selected_area.study_area_id))
                            cls_label = study_area_classification_label(
                                selected_area.study_area_id,
                                records,
                            )
                            ui.label(cls_label).classes("hmap-badge hmap-badge-muted")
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
                                    ui.navigate.to(
                                        _priority_url(
                                            str(event.value),
                                            threshold,
                                            allow_partial_bool,
                                            weights,
                                        )
                                    )
                                    if event.value
                                    and str(event.value) != selected_area.study_area_id
                                    else None
                                ),
                            ).props('dense outlined aria-label="Select study area"').classes(
                                "hmap-area-select"
                            )

                with ui.element("main").classes("workspace-content hmap-content"):
                    render_page_heading(
                        "Health Priority Intelligence",
                        "Explainable priority scores across health burden, exposure, access, "
                        "and capacity.",
                    )

                    if selected_area is None or result is None:
                        render_empty_state(
                            "Health Priority unavailable.",
                            "Select a configured study area to evaluate priority dimensions.",
                        )
                        return

                    if result.is_partial_score or not result.is_complete_score:
                        with ui.element("div").props('role="status"').classes("hmap-banner-warn"):
                            ui.icon("warning_amber").props("aria-hidden=true")
                            ui.label(
                                result.reason
                                or "Priority assessment is incomplete due to missing dimensions."
                            )

                    score_display = (
                        f"{result.overall_score:.1f} / 100"
                        if result.overall_score is not None
                        else "Unavailable"
                    )
                    cards = (
                        ("Priority Index", score_display, result.status_label),
                        (
                            "Geographic scope",
                            result.geographic_entity,
                            f"{result.geographic_level} · {result.country_iso2}",
                        ),
                        (
                            "Missing dimensions",
                            f"{len(result.missing_dimensions)}",
                            ", ".join(result.missing_dimensions) or "None",
                        ),
                        (
                            "Methodology",
                            result.methodology_version,
                            f"Threshold {result.threshold_minutes} min",
                        ),
                    )
                    with ui.element("section").classes("hmap-kpis"):
                        for title, value, note in cards:
                            with ui.element("div").classes("hmap-kpi-card"):
                                ui.label(title).classes("hmap-kpi-label")
                                ui.label(value).classes("hmap-kpi-value")
                                ui.label(note).classes("hmap-kpi-note")

                    if accessibility_evidence is not None:
                        render_accessibility_context(
                            accessibility_evidence,
                            threshold_minutes=result.threshold_minutes,
                            heading="Accessibility input context",
                        )
                    else:
                        ui.label(
                            "Accessibility input provenance is unavailable or inconsistent. "
                            "The accessibility gap and population exposure dimensions are not "
                            "presented as current without that verification."
                        ).classes("hmap-banner-warn")

                    # Configurable scenario controls
                    with ui.element("section").classes("hmap-panel hb-controls"):
                        with ui.element("h2").classes("hmap-panel-heading"):
                            ui.label("Configurable scenario & weights")
                        with ui.element("div").classes("hb-filter-row"):
                            t_sel = ui.select(
                                options={t: f"{t} min" for t in (15, 30, 45, 60, 90, 120)},
                                value=result.threshold_minutes,
                                label="Travel-time threshold",
                            ).props("dense outlined").classes("hb-filter-select")
                            partial_cb = ui.checkbox(
                                "Allow partial score when dimensions are missing",
                                value=allow_partial_bool,
                            )
                        with ui.element("div").classes("hb-filter-row"):
                            wb = ui.number(
                                "Health burden weight",
                                value=weights.health_burden,
                                min=0.0,
                                max=1.0,
                                step=0.05,
                            ).props("dense outlined")
                            we = ui.number(
                                "Population exposure weight",
                                value=weights.population_exposure,
                                min=0.0,
                                max=1.0,
                                step=0.05,
                            ).props("dense outlined")
                            wa = ui.number(
                                "Accessibility gap weight",
                                value=weights.accessibility_gap,
                                min=0.0,
                                max=1.0,
                                step=0.05,
                            ).props("dense outlined")
                            wc = ui.number(
                                "Capacity deficit weight",
                                value=weights.capacity_deficit,
                                min=0.0,
                                max=1.0,
                                step=0.05,
                            ).props("dense outlined")

                        def apply_scenario() -> None:
                            new_w = PriorityWeights(
                                health_burden=float(wb.value or 0.0),
                                population_exposure=float(we.value or 0.0),
                                accessibility_gap=float(wa.value or 0.0),
                                capacity_deficit=float(wc.value or 0.0),
                            )
                            ui.navigate.to(
                                _priority_url(
                                    selected_area.study_area_id,
                                    int(t_sel.value or 30),
                                    bool(partial_cb.value),
                                    new_w,
                                )
                            )

                        with ui.row().classes("gap-3"):
                            ui.button("Apply scenario", on_click=apply_scenario).props(
                                "color=primary"
                            )
                            ui.link(
                                "Ask AI Assistant about this priority",
                                f"/assistant?study_area_id={selected_area.study_area_id}",
                            ).classes("action-link action-secondary")

                    if sensitivity is not None:
                        with ui.element("section").classes("priority-sensitivity-panel"):
                            ui.label("Priority weight sensitivity").classes("quality-heading")
                            ui.label(
                                "Preset scenarios vary methodological weights over the "
                                "same persisted inputs."
                            ).classes("hb-card-subtitle")
                            with ui.expansion("Read sensitivity scenarios").classes(
                                "w-full hr-secondary-disclosure"
                            ):
                                for scenario in sensitivity.scenarios:
                                    score = (
                                        f"{scenario.overall_score:.1f} / 100"
                                        if scenario.overall_score is not None
                                        else "Unavailable"
                                    )
                                    difference = (
                                        f"{scenario.score_difference:+.1f}"
                                        if scenario.score_difference is not None
                                        else "N/A"
                                    )
                                    completeness = (
                                        "complete"
                                        if scenario.is_complete_score
                                        else "partial/incomplete"
                                    )
                                    ui.label(
                                        f"{scenario.name}: {score} "
                                        f"(difference {difference}; "
                                        f"{completeness})"
                                    ).classes("hb-meta-value")
                                for note in sensitivity.notes:
                                    ui.label(note).classes("hmap-layer-note")

                    # Dimension breakdown
                    with ui.element("div").classes("hb-card-grid"):
                        for dim in result.dimensions:
                            badge_lbl, badge_cls = _DIM_BADGE[dim.status]
                            with ui.element("article").classes("hb-card"):
                                with ui.element("div").classes("hb-card-header"):
                                    with ui.element("div").classes("hb-card-title-group"):
                                        ui.label(dim.label).classes("hb-card-title")
                                        ui.label(
                                            "Level: "
                                            f"{dim.geographic_level or result.geographic_level}"
                                        ).classes("hb-card-subtitle")
                                    ui.label(badge_lbl).classes(f"hmap-badge {badge_cls}")

                                with ui.element("div").classes("hb-card-metric-row"):
                                    ui.label(
                                        f"{dim.normalized_score:.1f} / 100"
                                        if dim.normalized_score is not None
                                        else "Unavailable"
                                    ).classes("hb-card-value")
                                    ui.label(
                                        f"(raw: {dim.raw_value:,.1f} {dim.raw_unit or ''})"
                                        if dim.raw_value is not None
                                        else ""
                                    ).classes("hb-card-unit")

                                with ui.element("div").classes("hb-meta-grid"):
                                    with ui.element("div").classes("hb-meta-item"):
                                        ui.label("Configured / effective weight").classes(
                                            "hb-meta-label"
                                        )
                                        eff = (
                                            f"{dim.effective_weight:.2f}"
                                            if dim.effective_weight is not None
                                            else "0.00"
                                        )
                                        ui.label(
                                            f"{dim.configured_weight:.2f} -> {eff}"
                                        ).classes("hb-meta-value")
                                    with ui.element("div").classes("hb-meta-item"):
                                        ui.label("Weighted contribution").classes("hb-meta-label")
                                        ui.label(
                                            f"{dim.weighted_contribution:.2f}"
                                            if dim.weighted_contribution is not None
                                            else "0.00"
                                        ).classes("hb-meta-value")
                                    with ui.element("div").classes("hb-meta-item"):
                                        ui.label("Normalization").classes("hb-meta-label")
                                        ui.label(dim.normalization_method).classes("hb-meta-value")
                                    if dim.source_references:
                                        with ui.element("div").classes("hb-meta-item"):
                                            ui.label("Sources").classes("hb-meta-label")
                                            ui.label(", ".join(dim.source_references)).classes(
                                                "hb-meta-value"
                                            )
                                if dim.reason or dim.uncertainty_note:
                                    ui.label(dim.reason or dim.uncertainty_note or "").classes(
                                        "hb-card-note"
                                    )

                    with ui.element("section").classes("hmap-panel hb-limitations"):
                        with ui.element("h2").classes("hmap-panel-heading"):
                            ui.label("Methodological limitations")
                        for lim in result.limitations:
                            ui.label(f"• {lim}").classes("hmap-limitation-item")
