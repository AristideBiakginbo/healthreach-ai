"""NiceGUI Health Burden Intelligence workspace (/health-burden)."""

from __future__ import annotations

import logging
from collections.abc import Callable
from urllib.parse import urlencode

from nicegui import ui

from app.config import get_settings
from app.data_engineering.catalog import list_catalog, list_study_areas
from app.domain.study_area import StudyArea
from app.health_burden.catalog import (
    WHO_TB_INCIDENCE_INDICATOR_ID,
    load_health_burden_catalog,
)
from app.health_burden.schemas import (
    GeographicContextLevel,
    HealthBurdenContextResponse,
    HealthObservation,
    IndicatorDefinition,
    ObservationStatus,
    ServiceAvailability,
    SourceDataset,
    StatisticClassification,
    TemporalTrendResponse,
)
from app.health_burden.service import (
    analyze_health_burden_trend,
    get_health_burden_context,
)
from app.ui.components import render_empty_state, render_page_heading
from app.ui.shell import render_app_navigation
from app.ui.study_area_selection import (
    select_default_study_area,
    study_area_classification_label,
)
from app.ui.theme import apply_theme

logger = logging.getLogger(__name__)

_LEVEL_LABELS: dict[GeographicContextLevel, str] = {
    GeographicContextLevel.STUDY_AREA: "Study Area",
    GeographicContextLevel.PARENT_REGION: "Parent Region",
    GeographicContextLevel.COUNTRY: "Country Context",
}

_CLASSIFICATION_BADGE: dict[StatisticClassification, tuple[str, str]] = {
    StatisticClassification.OBSERVED: ("Observed", "hmap-badge-ok"),
    StatisticClassification.ESTIMATED: ("Survey estimate", "hmap-badge-warn"),
    StatisticClassification.MODELED: ("Modeled estimate", "hb-badge-info"),
    StatisticClassification.DERIVED: ("Derived", "hmap-badge-muted"),
    StatisticClassification.SYNTHETIC: ("Synthetic", "hmap-badge-danger"),
}


def _health_burden_url(
    study_area_id: str,
    level: GeographicContextLevel,
    classification: str = "all",
    condition_id: str = "all",
) -> str:
    params = {
        "study_area_id": study_area_id,
        "level": level.value,
    }
    if classification != "all":
        params["classification"] = classification
    if condition_id != "all":
        params["condition_id"] = condition_id
    return f"/health-burden?{urlencode(params)}"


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
    if selected is not None:
        return selected
    return min(
        areas,
        key=lambda area: (area.study_area_id.casefold(), area.study_area_id),
    )


def _format_value(obs: HealthObservation) -> str:
    if obs.status != ObservationStatus.AVAILABLE or obs.value is None:
        return f"Unavailable ({obs.status.value})"
    if obs.value.is_integer():
        return f"{int(obs.value):,}"
    return f"{obs.value:,.2f}"


def _render_level_banner(
    study_area: StudyArea,
    level: GeographicContextLevel,
    observations: tuple[HealthObservation, ...],
    source_provenance: tuple[SourceDataset, ...] = (),
) -> None:
    if level == GeographicContextLevel.STUDY_AREA:
        region_name = study_area.administrative_region or study_area.country_name
        limitations = [
            limitation
            for source in source_provenance
            for limitation in source.known_limitations
        ]
        with ui.element("div").props('role="status"').classes("hb-banner-info"):
            ui.icon("location_on").props("aria-hidden=true")
            with ui.element("div").classes("hb-banner-body"):
                ui.label(
                    f"Study-area observations only · {region_name} "
                    f"({study_area.study_area_id})"
                ).classes("hb-banner-title")
                ui.label(
                    "Regional and national statistics are not downscaled or displayed here."
                ).classes("hb-banner-copy hb-banner-emphasis")
            if limitations:
                with ui.expansion(
                    f"Source limitations & interpretation ({len(limitations)})"
                ).props("dense").classes("w-full hr-banner-disclosure"):
                    for limitation in limitations:
                        ui.label(limitation).classes("hb-banner-copy")
    elif level == GeographicContextLevel.PARENT_REGION:
        parent_name = study_area.parent_administrative_region or "Parent region"
        sample_sizes = sorted(
            {obs.sample_size for obs in observations if obs.sample_size is not None}
        )
        sample_text = (
            f" Survey sample size: {', '.join(f'{n:,} households' for n in sample_sizes)}."
            if sample_sizes
            else ""
        )
        with ui.element("div").props('role="status"').classes("hmap-banner-warn"):
            ui.icon("layers").props("aria-hidden=true")
            with ui.element("div").classes("hb-banner-body"):
                ui.label(
                    f"Parent-region context: {parent_name}. Regional survey estimates "
                    "and regional surveillance totals are NOT province-level measurements "
                    f"for {study_area.administrative_region or study_area.study_area_id}."
                    + sample_text
                ).classes("hb-banner-title")
    else:
        with ui.element("div").props('role="status"').classes("hmap-banner-warn"):
            ui.icon("public").props("aria-hidden=true")
            with ui.element("div").classes("hb-banner-body"):
                ui.label(
                    f"Country context ({study_area.country_name} / {study_area.iso_country_code}): "
                    "National modeled incidence rates, survey proportions, and surveillance "
                    "totals cannot be attributed to subnational districts."
                ).classes("hb-banner-title")


def _render_observation_card(
    obs: HealthObservation,
    indicator: IndicatorDefinition | None,
    source: SourceDataset | None,
) -> None:
    badge_label, badge_cls = _CLASSIFICATION_BADGE[obs.statistic_classification]
    measure_label = (
        indicator.measure_type.value.replace("_", " ").title()
        if indicator is not None
        else "Measure"
    )
    with ui.element("article").classes("hb-card"):
        with ui.element("div").classes("hb-card-header"):
            with ui.element("div").classes("hb-card-title-group"):
                ui.label(indicator.name if indicator is not None else obs.indicator_id).classes(
                    "hb-card-title"
                )
                ui.label(
                    f"{obs.geographic_unit.name} · {obs.geographic_unit.source_geography_level} "
                    f"· Period {obs.period.label}"
                ).classes("hb-card-subtitle")
            with ui.element("div").classes("hb-card-badges"):
                ui.label(badge_label).classes(f"hmap-badge {badge_cls}")
                ui.label(measure_label).classes("hmap-badge hmap-badge-muted")

        with ui.element("div").classes("hb-card-metric-row"):
            ui.label(_format_value(obs)).classes("hb-card-value")
            ui.label(obs.unit).classes("hb-card-unit")

        if indicator is not None:
            ui.label(indicator.numerator_semantics).classes("hb-card-definition")

        with ui.expansion("Provenance, denominator and uncertainty").classes(
            "w-full hr-secondary-disclosure hb-provenance-disclosure"
        ):
            with ui.element("div").classes("hb-meta-grid"):
                _meta_row("Condition", obs.condition_id.replace("_", " "))
                _meta_row(
                    "Geography code",
                    f"{obs.geographic_unit.source_geography_code} "
                    f"({obs.geographic_unit.source_geography_code_system})",
                )
                _meta_row(
                    "Denominator",
                    obs.denominator_reference or obs.denominator_semantics,
                )
                if obs.uncertainty is not None:
                    _meta_row(
                        "Uncertainty",
                        f"{obs.uncertainty.lower:,.2f} – {obs.uncertainty.upper:,.2f} "
                        f"({obs.uncertainty.meaning})",
                    )
                else:
                    _meta_row("Uncertainty", "Not published in source")
                if obs.sample_size is not None:
                    _meta_row("Survey sample size", f"{obs.sample_size:,} households")
                if obs.strata:
                    strata_text = ", ".join(
                        f"{s.dimension_name}: {s.label or s.source_code or ''}"
                        for s in obs.strata
                    )
                    _meta_row("Strata", strata_text)
                _meta_row(
                    "Source",
                    source.product_name if source is not None else obs.source_dataset_id,
                )
                _meta_row("Source table / ref", obs.source_table_reference or "Not recorded")
                if source is not None:
                    _meta_row("Reuse / license", source.license_status.value.replace("_", " "))
            if obs.limitations:
                with ui.element("div").classes("hb-card-notes"):
                    for note in obs.limitations[:3]:
                        ui.label(f"• {note}").classes("hb-card-note")


def _meta_row(label: str, value: str) -> None:
    with ui.element("div").classes("hb-meta-item"):
        ui.label(label).classes("hb-meta-label")
        ui.label(value).classes("hb-meta-value")


def _render_trend_panel(
    trend: TemporalTrendResponse,
) -> None:
    with ui.element("section").classes("hmap-panel hb-trend-panel"):
        with ui.element("h2").classes("hmap-panel-heading"):
            ui.label("Validated temporal trend (Country context · WHO TB incidence)")
        if trend.status != ServiceAvailability.AVAILABLE or not trend.points:
            ui.label(
                trend.reason or "No comparable multi-period trend is available."
            ).classes("hmap-supporting-copy")
            return

        delta_sign = "+" if (trend.absolute_change or 0.0) > 0 else ""
        pct_text = (
            f" ({delta_sign}{trend.percent_change:.1f}%)"
            if trend.percent_change is not None
            else ""
        )
        geo_name = trend.geographic_unit.name if trend.geographic_unit else "Country"
        ui.label(
            f"{geo_name} · {trend.start_period}–{trend.end_period}: "
            f"{trend.points[0].value:.1f} → {trend.points[-1].value:.1f} {trend.unit} "
            f"({delta_sign}{trend.absolute_change:.1f}{pct_text})."
        ).classes("hb-trend-summary")

        # Show concise milestone rows (every 5 years + latest) without interpolating.
        milestone_indices = sorted(
            {0, len(trend.points) - 1}
            | {idx for idx, pt in enumerate(trend.points) if pt.start_date.year % 5 == 0}
        )
        with ui.element("div").classes("hb-trend-grid"):
            for idx in milestone_indices:
                pt = trend.points[idx]
                ui.label(pt.period_label).classes("hb-trend-year")
                ui.label(f"{pt.value:.1f}").classes("hb-trend-val")
                ui.label(
                    f"[{pt.uncertainty.lower:.1f}–{pt.uncertainty.upper:.1f}]"
                    if pt.uncertainty is not None
                    else "UI n/a"
                ).classes("hb-trend-ui")
        ui.label(
            "All periods verified via check_observations_comparable() with identical "
            "source vintage; missing periods are never interpolated."
        ).classes("hmap-supporting-copy")


def register_health_burden_page() -> None:
    """Register the /health-burden NiceGUI workspace page."""

    @ui.page("/health-burden")
    def health_burden_page(
        study_area_id: str | None = None,
        level: str = GeographicContextLevel.STUDY_AREA.value,
        classification: str = "all",
        condition_id: str = "all",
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
            selected_level = GeographicContextLevel(level)
        except ValueError:
            selected_level = GeographicContextLevel.STUDY_AREA

        try:
            areas = tuple(list_study_areas())
        except Exception:
            logger.exception("Could not read study areas for /health-burden")
            areas = ()

        selected_area = _select_study_area(areas, study_area_id)
        context: HealthBurdenContextResponse | None = None
        trend: TemporalTrendResponse | None = None
        load_error: str | None = None

        try:
            catalog = load_health_burden_catalog()
            indicators_by_id = {item.indicator_id: item for item in catalog.indicators}
            sources_by_id = {item.source_dataset_id: item for item in catalog.sources}
            conditions_by_id = {item.condition_id: item for item in catalog.conditions}
        except Exception:
            logger.exception("Could not load health burden catalog")
            indicators_by_id = {}
            sources_by_id = {}
            conditions_by_id = {}

        if selected_area is not None:
            try:
                context = get_health_burden_context(
                    study_area_id=selected_area.study_area_id,
                )
                if selected_level == GeographicContextLevel.COUNTRY:
                    trend = analyze_health_burden_trend(
                        country_iso2=selected_area.iso_country_code,
                        indicator_id=WHO_TB_INCIDENCE_INDICATOR_ID,
                    )
            except Exception:
                logger.exception(
                    "Could not load health burden context for %s",
                    selected_area.study_area_id,
                )
                load_error = "Health burden snapshots could not be loaded for this study area."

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
                            ui.label("Health Burden").classes("breadcrumb-current")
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
                                        _health_burden_url(
                                            str(event.value),
                                            selected_level,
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
                        "Health Burden Intelligence",
                        "Observed, estimated, and modeled health indicators at their reported "
                        "geographic level.",
                    )

                    if selected_area is None:
                        render_empty_state(
                            "No study areas available.",
                            "Configure a study area before viewing health burden data.",
                        )
                        return

                    if load_error is not None or context is None:
                        render_empty_state(
                            "Health burden data unavailable.",
                            load_error or "No health burden context could be loaded.",
                        )
                        return

                    # Summary counts across strictly separated geographic levels.
                    cards = (
                        (
                            "Study Area observations",
                            f"{len(context.study_area_observations):,}",
                            selected_area.administrative_region or selected_area.study_area_id,
                        ),
                        (
                            "Parent Region context",
                            f"{len(context.parent_region_observations):,}",
                            selected_area.parent_administrative_region or "Not configured",
                        ),
                        (
                            "Country Context",
                            f"{len(context.country_observations):,}",
                            f"{selected_area.country_name} ({selected_area.iso_country_code})",
                        ),
                        (
                            "Verified sources",
                            f"{len(context.source_provenance):,}",
                            "Catalogued & checksummed",
                        ),
                    )
                    with ui.element("section").props(
                        'aria-label="Geographic scope counts"'
                    ).classes("hmap-kpis"):
                        for title, value, note in cards:
                            with ui.element("div").classes("hmap-kpi-card"):
                                ui.label(title).classes("hmap-kpi-label")
                                ui.label(value).classes("hmap-kpi-value")
                                ui.label(note).classes("hmap-kpi-note")

                    # Geographic level switcher + filters.
                    with ui.element("section").classes("hmap-panel hb-controls"):
                        with ui.element("div").classes("hb-level-tabs"):
                            for lvl in (
                                GeographicContextLevel.STUDY_AREA,
                                GeographicContextLevel.PARENT_REGION,
                                GeographicContextLevel.COUNTRY,
                            ):
                                is_current = lvl == selected_level
                                target = _health_burden_url(
                                    selected_area.study_area_id,
                                    lvl,
                                    classification,
                                    condition_id,
                                )
                                ui.link(_LEVEL_LABELS[lvl], target).classes(
                                    "hb-tab-link" + (" hb-tab-active" if is_current else "")
                                ).props(
                                    'aria-current="page"' if is_current else ""
                                )

                        with ui.element("div").classes("hb-filter-row"):
                            cls_options = {
                                "all": "All classifications",
                                "observed": "Observed (administrative)",
                                "estimated": "Estimated (survey)",
                                "modeled": "Modeled (WHO / statistical)",
                            }
                            ui.select(
                                options=cls_options,
                                value=classification if classification in cls_options else "all",
                                label="Classification",
                                on_change=lambda event: ui.navigate.to(
                                    _health_burden_url(
                                        selected_area.study_area_id,
                                        selected_level,
                                        str(event.value or "all"),
                                        condition_id,
                                    )
                                ),
                            ).props('dense outlined aria-label="Filter by classification"').classes(
                                "hb-filter-select"
                            )

                            cond_options = {"all": "All conditions"} | {
                                cid: cond.preferred_label
                                for cid, cond in sorted(conditions_by_id.items())
                            }
                            ui.select(
                                options=cond_options,
                                value=condition_id if condition_id in cond_options else "all",
                                label="Condition",
                                on_change=lambda event: ui.navigate.to(
                                    _health_burden_url(
                                        selected_area.study_area_id,
                                        selected_level,
                                        classification,
                                        str(event.value or "all"),
                                    )
                                ),
                            ).props('dense outlined aria-label="Filter by condition"').classes(
                                "hb-filter-select"
                            )

                    raw_obs = {
                        GeographicContextLevel.STUDY_AREA: context.study_area_observations,
                        GeographicContextLevel.PARENT_REGION: context.parent_region_observations,
                        GeographicContextLevel.COUNTRY: context.country_observations,
                    }[selected_level]

                    _render_level_banner(
                        selected_area,
                        selected_level,
                        raw_obs,
                        context.source_provenance,
                    )

                    filtered = [
                        obs
                        for obs in raw_obs
                        if (
                            classification == "all"
                            or obs.statistic_classification.value == classification
                        )
                        and (condition_id == "all" or obs.condition_id == condition_id)
                    ]

                    if trend is not None:
                        _render_trend_panel(trend)

                    if not filtered:
                        render_empty_state(
                            f"No observations available for {_LEVEL_LABELS[selected_level]}.",
                            (
                                "No persisted, validated observations match this geographic "
                                "level and filter combination. Absence of data is never "
                                "interpreted as zero cases or absence of disease."
                            ),
                        )
                    else:
                        # Order most recent period first while preserving exact rows.
                        display_obs = sorted(
                            filtered,
                            key=lambda item: (
                                -item.period.start_date.year,
                                item.condition_id,
                                item.indicator_id,
                            ),
                        )
                        with ui.element("div").classes("hb-card-grid"):
                            for obs in display_obs[:60]:
                                _render_observation_card(
                                    obs,
                                    indicators_by_id.get(obs.indicator_id),
                                    sources_by_id.get(obs.source_dataset_id),
                                )
                        if len(display_obs) > 60:
                            ui.label(
                                f"Showing 60 most recent records of {len(display_obs)} "
                                "total records for this level."
                            ).classes("hmap-supporting-copy")

                    # Source provenance & safeguards footer.
                    with ui.element("section").classes("hmap-panel hb-limitations"):
                        with ui.element("h2").classes("hmap-panel-heading"):
                            ui.label("Geographic and statistical safeguards")
                        for item in context.limitations:
                            ui.label(f"• {item}").classes("hmap-limitation-item")
                        for src in context.source_provenance:
                            ui.label(
                                f"• {src.publisher} — {src.product_name} "
                                f"(license: {src.license_status.value.replace('_', ' ')})"
                            ).classes("hmap-limitation-item")
