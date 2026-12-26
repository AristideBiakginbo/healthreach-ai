"""Public, workspace, and diagnostics pages."""

import asyncio
import html
import json
import logging
import math
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import cast
from urllib.parse import urlencode

import geopandas as gpd
from nicegui import ui
from nicegui.elements.leaflet import Leaflet
from nicegui.events import UploadEventArguments
from pydantic import ValidationError
from shapely.errors import GEOSException

from app.api.data import DataStatus, get_data_status
from app.config import get_settings
from app.data_engineering.catalog import (
    list_catalog,
    list_study_areas,
)
from app.data_engineering.classification import unambiguous_study_area_classification
from app.data_engineering.local_import import LocalImportError, import_uploaded_dataset
from app.data_engineering.pipeline import run_synthetic_pipeline
from app.data_engineering.schemas import (
    DataClassification,
    DatasetCatalogRecord,
    DatasetStatus,
    ValidationStatus,
)
from app.data_engineering.storage import study_area_directory
from app.domain.study_area import DataAvailability, StudyArea
from app.equity.service import (
    get_equity_status,
    get_equity_summary,
)
from app.geospatial.configuration import (
    AccessibilityConfiguration,
    available_facility_categories,
    effective_facility_categories,
    resolve_accessibility_configuration,
)
from app.geospatial.evidence import AccessibilityEvidence, load_accessibility_evidence
from app.geospatial.service import (
    accessibility_outputs_are_current,
    run_accessibility,
)
from app.ui.accessibility_view import render_accessibility_context
from app.ui.assistant import register_assistant_page
from app.ui.auth import register_auth_pages
from app.ui.components import (
    render_brand_lockup,
    render_empty_state,
    render_page_heading,
)
from app.ui.copy import (
    WORKSPACE_NAVIGATION_GROUPS,
)
from app.ui.health_burden import register_health_burden_page
from app.ui.health_map import configure_basemap
from app.ui.landing import render_landing_page
from app.ui.map_center import register_map_center_page
from app.ui.priority_intelligence import register_health_priority_page
from app.ui.resource_planning import register_resource_planning_page
from app.ui.shell import render_app_navigation
from app.ui.study_area_selection import (
    select_default_study_area,
    study_area_classification_label,
)
from app.ui.theme import apply_theme

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ReadinessSnapshot:
    study_areas: tuple[StudyArea, ...]
    catalog_records: tuple[DatasetCatalogRecord, ...]
    status: DataStatus | None
    metadata_unavailable: bool = False


@dataclass(frozen=True)
class PersistedAccessibilityAnalysis:
    summary: dict[str, object] | None
    thresholds: tuple[int, ...] = ()
    facility_types: tuple[str, ...] = ()
    issue: str | None = None
    stale: bool = False
    evidence: AccessibilityEvidence | None = None


def _load_readiness_snapshot(study_area_id: str | None = None) -> ReadinessSnapshot:
    """Load catalog-backed readiness through the existing study-area and status services."""
    try:
        study_areas = tuple(list_study_areas())
        status = get_data_status(study_area_id)
        catalog_records = tuple(list_catalog(study_area_id))
    except (OSError, json.JSONDecodeError, ValidationError):
        logger.exception("Study-area readiness metadata could not be loaded")
        return ReadinessSnapshot((), (), None, metadata_unavailable=True)
    return ReadinessSnapshot(study_areas, catalog_records, status)


def _load_persisted_accessibility_analysis(
    directory: Path,
    study_area_id: str,
    configuration: AccessibilityConfiguration,
) -> PersistedAccessibilityAnalysis:
    metadata_path = directory / "accessibility-analysis.json"
    summary_path = directory / "accessibility-summary.json"
    if not metadata_path.is_file() or not summary_path.is_file():
        return PersistedAccessibilityAnalysis(
            None,
            issue="No persisted analysis with recorded parameters is available.",
        )
    try:
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        summary = json.loads(summary_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return PersistedAccessibilityAnalysis(
            None,
            issue="Persisted analysis metadata could not be read.",
        )
    if not isinstance(metadata, dict) or not isinstance(summary, dict):
        return PersistedAccessibilityAnalysis(
            None,
            issue="Persisted analysis metadata has an invalid format.",
        )
    try:
        outputs_are_current = accessibility_outputs_are_current(directory, configuration)
    except (OSError, ValueError, RuntimeError):
        logger.warning(
            "Could not verify persisted accessibility analysis provenance in %s",
            directory,
            exc_info=True,
        )
        outputs_are_current = False
    if outputs_are_current is not True:
        return PersistedAccessibilityAnalysis(
            None,
            issue="Stored accessibility analysis is out of date or lacks provenance.",
            stale=True,
        )
    parameters = metadata.get("parameters")
    thresholds_value = parameters.get("threshold_minutes") if isinstance(parameters, dict) else None
    facility_types_value = (
        parameters.get("facility_types") if isinstance(parameters, dict) else None
    )
    analysis_id = metadata.get("analysis_id")
    if (
        metadata.get("study_area_id") != study_area_id
        or (
            isinstance(metadata.get("configuration_fingerprint"), str)
            and metadata["configuration_fingerprint"] != configuration.fingerprint
        )
        or not isinstance(analysis_id, str)
        or not analysis_id
        or analysis_id != summary.get("analysis_id")
        or not isinstance(thresholds_value, list)
        or not thresholds_value
        or not all(type(value) is int and value > 0 for value in thresholds_value)
        or len(set(thresholds_value)) != len(thresholds_value)
        or not isinstance(facility_types_value, list)
        or not all(isinstance(value, str) and bool(value.strip()) for value in facility_types_value)
    ):
        return PersistedAccessibilityAnalysis(
            None,
            issue="Persisted analysis parameters are incomplete or inconsistent.",
        )
    return PersistedAccessibilityAnalysis(
        summary=summary,
        thresholds=tuple(thresholds_value),
        facility_types=tuple(facility_types_value),
        evidence=load_accessibility_evidence(
            study_area_id,
            metadata=metadata,
            summary=summary,
            configuration=configuration,
            assume_current=True,
        ),
    )


def _coverage_row(
    summary: dict[str, object],
    threshold_minutes: int,
) -> dict[str, object] | None:
    coverage = summary.get("coverage")
    if not isinstance(coverage, list):
        return None
    return next(
        (
            cast(dict[str, object], row)
            for row in coverage
            if isinstance(row, dict) and row.get("threshold_min") == threshold_minutes
        ),
        None,
    )


def _format_summary_number(value: object, decimal_places: int = 0) -> str:
    if (
        not isinstance(value, (int, float))
        or isinstance(value, bool)
        or not math.isfinite(float(value))
    ):
        return "Unavailable"
    return f"{value:,.{decimal_places}f}"


def _selected_facility_types(value: object) -> tuple[str, ...]:
    if not isinstance(value, (list, tuple)):
        return ()
    return tuple(sorted({item for item in value if isinstance(item, str)}))


def _validate_accessibility_run_parameters(
    threshold_value: object,
    facility_values: object,
    allowed_thresholds: tuple[int, ...],
    allowed_facility_types: set[str],
) -> tuple[int, tuple[str, ...]]:
    if type(threshold_value) is not int or threshold_value not in allowed_thresholds:
        raise ValueError("Select an available travel-time threshold before running analysis.")
    if facility_values is None:
        facility_values = ()
    if not isinstance(facility_values, (list, tuple)) or not all(
        isinstance(value, str) and value in allowed_facility_types for value in facility_values
    ):
        raise ValueError("Select valid facility types or leave the filter empty.")
    return threshold_value, tuple(
        sorted({value for value in facility_values if isinstance(value, str)})
    )


def _persisted_parameters_match(
    persisted: PersistedAccessibilityAnalysis | None,
    threshold_minutes: int,
    facility_types: tuple[str, ...],
) -> bool:
    return (
        persisted is not None
        and persisted.summary is not None
        and threshold_minutes in persisted.thresholds
        and tuple(sorted(persisted.facility_types)) == facility_types
    )


def _load_accessibility_map_data(
    directory: Path,
) -> tuple[
    dict[str, object] | None,
    gpd.GeoDataFrame | None,
    tuple[float, float] | None,
    str | None,
]:
    boundary_geojson: dict[str, object] | None = None
    facilities: gpd.GeoDataFrame | None = None
    center: tuple[float, float] | None = None
    boundary_notice: str | None = None

    boundary_path = directory / "administrative.geojson"
    if boundary_path.is_file():
        try:
            boundary = gpd.read_file(boundary_path).to_crs("EPSG:4326")
            boundary = boundary[boundary.geometry.notna() & ~boundary.geometry.is_empty]
            if boundary.empty:
                boundary_notice = "Study-area boundary geometry is empty."
            else:
                union = boundary.geometry.union_all()
                centroid = union.centroid
                if union.is_empty or not math.isfinite(centroid.x + centroid.y):
                    boundary_notice = "Study-area boundary geometry is unavailable."
                else:
                    payload = json.loads(boundary.to_json())
                    if isinstance(payload, dict):
                        boundary_geojson = payload
                        center = (centroid.y, centroid.x)
                    else:
                        boundary_notice = "Study-area boundary geometry is unavailable."
        except (OSError, ValueError, RuntimeError, GEOSException):
            logger.warning(
                "Could not load accessibility boundary geometry from %s",
                boundary_path,
                exc_info=True,
            )
            boundary_notice = "Study-area boundary geometry could not be loaded."
    else:
        boundary_notice = "Study-area boundary geometry is missing."

    facilities_path = directory / "facilities.geojson"
    if facilities_path.is_file():
        try:
            facilities = gpd.read_file(facilities_path).to_crs("EPSG:4326")
            facilities = facilities[facilities.geometry.notna() & ~facilities.geometry.is_empty]
        except (OSError, ValueError, RuntimeError, GEOSException):
            logger.warning(
                "Could not load accessibility facility geometry from %s",
                facilities_path,
                exc_info=True,
            )
            facilities = None

    if center is None and facilities is not None and not facilities.empty:
        try:
            centroid = facilities.geometry.union_all().centroid
            if not centroid.is_empty and math.isfinite(centroid.x + centroid.y):
                center = (centroid.y, centroid.x)
        except GEOSException:
            logger.warning(
                "Could not derive a map center from facility geometries in %s",
                facilities_path,
                exc_info=True,
            )

    return boundary_geojson, facilities, center, boundary_notice


def _add_accessibility_map_layers(
    map_widget: Leaflet,
    boundary_geojson: dict[str, object] | None,
    facilities: gpd.GeoDataFrame | None,
) -> None:
    if boundary_geojson is not None:
        map_widget.generic_layer(
            name="geoJSON",
            args=[
                boundary_geojson,
                {
                    "style": {
                        "color": "#134E4A",
                        "weight": 3,
                        "fillOpacity": 0.02,
                    },
                },
            ],
        )
    if facilities is not None:
        for _, row in facilities.head(100).iterrows():
            point = row.geometry.centroid
            if not point.is_empty and math.isfinite(point.x + point.y):
                map_widget.marker(latlng=(point.y, point.x))


def _classification_label(records: tuple[DatasetCatalogRecord, ...]) -> str:
    classifications = {record.classification for record in records}
    if classifications == {DataClassification.REAL}:
        return "Real-data study area"
    if classifications == {DataClassification.SYNTHETIC}:
        return "Synthetic demonstration"
    if classifications == {DataClassification.REAL, DataClassification.SYNTHETIC}:
        return "Mixed real and synthetic datasets"
    return "No catalog datasets"


def _catalog_status_summary(
    records: tuple[DatasetCatalogRecord, ...],
    status_getter: Callable[[DatasetCatalogRecord], str],
) -> str:
    counts: dict[str, int] = {}
    for record in records:
        status = status_getter(record).replace("_", " ")
        counts[status] = counts.get(status, 0) + 1
    return (
        " · ".join(f"{status.title()} {count}" for status, count in sorted(counts.items()))
        or "No catalog datasets"
    )


def _workspace_map_data_is_validated(
    records: tuple[DatasetCatalogRecord, ...],
) -> bool:
    return bool(records) and all(
        record.availability_status == DatasetStatus.VALIDATED
        and record.validation_status == ValidationStatus.VALIDATED
        for record in records
    )


def _render_workspace_geographic_overview(
    study_area_id: str,
    records: tuple[DatasetCatalogRecord, ...],
) -> None:
    with ui.element("section").classes("workspace-overview-panel"):
        ui.label("Geographic overview").classes("workspace-overview-heading")
        if not _workspace_map_data_is_validated(records):
            ui.label(
                "Map unavailable: catalog data for this study area is not fully validated."
            ).classes("workspace-overview-copy")
            return

        boundary, facilities, center, boundary_notice = _load_accessibility_map_data(
            study_area_directory(study_area_id)
        )
        if center is None:
            ui.label(
                "Map unavailable: no valid persisted boundary or facility locations "
                "could be loaded."
            ).classes("workspace-overview-copy")
        else:
            map_widget = ui.leaflet(center=center, zoom=8).classes("accessibility-map")
            configure_basemap(map_widget)
            map_widget.run_map_method("scrollWheelZoom.disable")
            _add_accessibility_map_layers(map_widget, boundary, facilities)
        if boundary_notice is not None:
            ui.label(boundary_notice).classes("workspace-overview-copy")


def _render_workspace_modules() -> None:
    modules = (
        (
            "Health Map",
            "Explore persisted layers together on the interactive map.",
            "/map",
        ),
        (
            "Health Burden",
            "Inspect disease notifications, survey estimates, and modeled burden by level.",
            "/health-burden",
        ),
        (
            "Health Priority",
            "Evaluate multi-dimensional priority scores, weights, and missing inputs.",
            "/health-priority",
        ),
        (
            "AI Assistant",
            "Ask evidence-grounded questions backed by deterministic platform tools.",
            "/assistant",
        ),
        (
            "Data Explorer",
            "Review datasets, provenance, and validation status.",
            "/data",
        ),
        (
            "Accessibility",
            "View persisted access results and recorded analysis parameters.",
            "/accessibility",
        ),
        (
            "Priority Intelligence",
            "Explore persisted equity-priority results for a study area.",
            "/priority",
        ),
        (
            "Resource Planning",
            "Inspect scenarios and reopen persisted planning solutions.",
            "/resource-planning",
        ),
    )
    with ui.element("section").classes("workspace-overview-section"):
        ui.label("Explore platform modules").classes("workspace-overview-heading")
        with ui.element("div").classes("workspace-module-grid"):
            for name, description, target in modules:
                with ui.link(target=target).classes("workspace-module-link"):
                    ui.label(name).classes("workspace-module-title")
                    ui.label(description).classes("workspace-module-copy")


def _readiness_summary(snapshot: ReadinessSnapshot) -> str:
    if snapshot.metadata_unavailable or snapshot.status is None:
        return "Study-area and catalog metadata could not be read; readiness is unknown."
    status = snapshot.status
    if status.study_area_count == 0:
        return "No study areas are configured."
    area_label = "study area" if status.study_area_count == 1 else "study areas"
    return (
        f"{status.study_area_count} {area_label} configured · "
        f"{status.validated_dataset_count} of {status.dataset_count} catalog datasets "
        "marked validated."
    )


def _readiness_state(snapshot: ReadinessSnapshot) -> str:
    if snapshot.metadata_unavailable or snapshot.status is None:
        return "Unknown"
    status = snapshot.status
    if status.study_area_count == 0:
        return "Not configured"
    if status.dataset_count == 0:
        return "No catalog data"
    if status.validated_dataset_count == 0:
        return "No validated datasets"
    if status.validated_dataset_count < status.dataset_count:
        return "Partially validated"
    return "Catalog validation recorded"


def register_pages() -> None:
    """Register the public site, product workspace, and diagnostics page."""

    register_auth_pages()

    @ui.page("/")
    def landing_page() -> None:
        readiness = _load_readiness_snapshot()
        apply_theme()
        area_lines: list[str] = []
        if not readiness.metadata_unavailable:
            for area in readiness.study_areas:
                area_records = tuple(
                    record
                    for record in readiness.catalog_records
                    if record.study_area_id == area.study_area_id
                )
                area_name = area.administrative_region or area.country_name
                area_lines.append(
                    f"{area_name} · {_classification_label(area_records)} · "
                    f"{area.data_availability.value.replace('_', ' ')}"
                )
        show_pilot_preview = bool(
            not readiness.metadata_unavailable
            and any(area.study_area_id == "morocco-azilal" for area in readiness.study_areas)
            and tuple(
                record
                for record in readiness.catalog_records
                if record.study_area_id == "morocco-azilal"
                and record.classification == DataClassification.REAL
                and record.availability_status == DatasetStatus.VALIDATED
                and record.validation_status == ValidationStatus.VALIDATED
            )
        )
        render_landing_page(
            readiness_summary=_readiness_summary(readiness),
            area_lines=tuple(area_lines),
            show_pilot_preview=show_pilot_preview,
        )

    @ui.page("/workspace")
    def workspace_page(study_area_id: str | None = None) -> None:
        readiness = _load_readiness_snapshot()
        areas = readiness.study_areas
        selected_area = next(
            (area for area in areas if area.study_area_id == study_area_id),
            None,
        )
        if selected_area is None:
            selected_area = select_default_study_area(
                areas,
                readiness.catalog_records,
                get_settings().preferred_real_pilot_study_area_id,
            )
        if selected_area is None and areas:
            selected_area = min(
                areas,
                key=lambda area: (
                    area.study_area_id.casefold(),
                    area.study_area_id,
                ),
            )
        apply_theme()
        # The map is the authenticated home. Browsers are upgraded to the live
        # map-first workspace; the server-rendered overview below remains as a
        # no-JavaScript fallback and preserves the catalog-backed readiness view.
        map_target = (
            "/map?" + urlencode({"study_area_id": study_area_id})
            if study_area_id
            else "/map"
        )
        ui.add_body_html(
            "<script>window.location.replace(" + json.dumps(map_target) + ");</script>"
        )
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
            render_app_navigation(toggle_navigation)
            with (
                ui.element("aside")
                .props('id="legacy-workspace-sidebar" aria-label="Legacy workspace navigation"')
                .classes("workspace-sidebar legacy-sidebar")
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
                            for label, icon, is_active in items:
                                if is_active:
                                    with (
                                        ui.link(target="/workspace")
                                        .props('aria-label="Overview" aria-current="page"')
                                        .classes("workspace-nav-link workspace-nav-link-active")
                                    ):
                                        ui.icon(icon).classes("workspace-nav-icon").props(
                                            "aria-hidden=true"
                                        )
                                        ui.label(label).classes("workspace-nav-label")
                                elif label == "Data Explorer":
                                    with (
                                        ui.link(target="/data")
                                        .props('aria-label="Data Explorer"')
                                        .classes("workspace-nav-link")
                                    ):
                                        ui.icon(icon).classes("workspace-nav-icon").props(
                                            "aria-hidden=true"
                                        )
                                        ui.label(label).classes("workspace-nav-label")
                                elif label == "Accessibility":
                                    with (
                                        ui.link(target="/accessibility")
                                        .props('aria-label="Accessibility"')
                                        .classes("workspace-nav-link")
                                    ):
                                        ui.icon(icon).classes("workspace-nav-icon").props(
                                            "aria-hidden=true"
                                        )
                                        ui.label(label).classes("workspace-nav-label")
                                elif label == "Priority Areas":
                                    with (
                                        ui.link(target="/priority")
                                        .props('aria-label="Priority Intelligence"')
                                        .classes("workspace-nav-link")
                                    ):
                                        ui.icon(icon).classes("workspace-nav-icon").props(
                                            "aria-hidden=true"
                                        )
                                        ui.label("Priority Intelligence").classes(
                                            "workspace-nav-label"
                                        )
                                elif label == "Health Map":
                                    with (
                                        ui.link(target="/map")
                                        .props('aria-label="Health Map"')
                                        .classes("workspace-nav-link")
                                    ):
                                        ui.icon(icon).classes("workspace-nav-icon").props(
                                            "aria-hidden=true"
                                        )
                                        ui.label(label).classes("workspace-nav-label")
                                elif label == "Health Burden":
                                    with (
                                        ui.link(target="/health-burden")
                                        .props('aria-label="Health Burden"')
                                        .classes("workspace-nav-link")
                                    ):
                                        ui.icon(icon).classes("workspace-nav-icon").props(
                                            "aria-hidden=true"
                                        )
                                        ui.label(label).classes("workspace-nav-label")
                                elif label == "Health Priority":
                                    with (
                                        ui.link(target="/health-priority")
                                        .props('aria-label="Health Priority"')
                                        .classes("workspace-nav-link")
                                    ):
                                        ui.icon(icon).classes("workspace-nav-icon").props(
                                            "aria-hidden=true"
                                        )
                                        ui.label(label).classes("workspace-nav-label")
                                elif label == "AI Assistant":
                                    with (
                                        ui.link(target="/assistant")
                                        .props('aria-label="AI Assistant"')
                                        .classes("workspace-nav-link")
                                    ):
                                        ui.icon(icon).classes("workspace-nav-icon").props(
                                            "aria-hidden=true"
                                        )
                                        ui.label(label).classes("workspace-nav-label")
                                elif label == "Resource Planning":
                                    with (
                                        ui.link(target="/resource-planning")
                                        .props('aria-label="Resource Planning"')
                                        .classes("workspace-nav-link")
                                    ):
                                        ui.icon(icon).classes("workspace-nav-icon").props(
                                            "aria-hidden=true"
                                        )
                                        ui.label(label).classes("workspace-nav-label")
                                else:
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

            with ui.element("div").classes("workspace-main"):
                with ui.element("header").classes("workspace-topbar"):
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
                            ui.label("Workspace")
                            ui.icon("chevron_right").props("aria-hidden=true")
                            ui.label("Overview").classes("breadcrumb-current")
                    with ui.element("div").classes("workspace-topbar-end"):
                        if readiness.metadata_unavailable:
                            ui.label("Study area context unavailable").props(
                                'aria-label="Study area context unavailable"'
                            ).classes("study-area-context")
                        elif selected_area is not None:
                            area_name = (
                                selected_area.administrative_region or selected_area.country_name
                            )
                            ui.label(
                                f"Study area · {area_name} · {selected_area.study_area_id}"
                            ).props('aria-label="Study area context"').classes("study-area-context")
                        else:
                            context = (
                                "No study area configured"
                                if not areas
                                else "No eligible study area selected"
                            )
                            ui.label(context).props(f'aria-label="{context}"').classes(
                                "study-area-context"
                            )

                with ui.element("main").classes("workspace-content"):
                    render_page_heading(
                        "Overview",
                        "Territorial overview of study-area data and planning workflows.",
                    )
                    if readiness.metadata_unavailable:
                        render_empty_state(
                            "Study-area status unavailable.",
                            "Metadata could not be read. Data readiness cannot be determined.",
                        )
                    elif selected_area is not None:
                        area_readiness = _load_readiness_snapshot(selected_area.study_area_id)
                        with ui.element("section").classes("workspace-area-summary"):
                            with ui.element("div").classes("workspace-area-heading"):
                                ui.icon("public").classes("workspace-area-icon")
                                with ui.element("div"):
                                    ui.label(
                                        selected_area.administrative_region
                                        or selected_area.country_name
                                    ).classes("workspace-area-title")
                                    ui.label(selected_area.study_area_id).classes(
                                        "workspace-area-id"
                                    )
                            if area_readiness.metadata_unavailable or area_readiness.status is None:
                                ui.label(
                                    "Catalog status unavailable; dataset readiness is unknown."
                                ).classes("workspace-overview-copy")
                            else:
                                area_status = area_readiness.status
                                availability_summary = _catalog_status_summary(
                                    area_readiness.catalog_records,
                                    lambda record: record.availability_status.value,
                                )
                                validation_summary = _catalog_status_summary(
                                    area_readiness.catalog_records,
                                    lambda record: record.validation_status.value,
                                )
                                ui.label(
                                    f"{_classification_label(area_readiness.catalog_records)} · "
                                    f"Study-area status: "
                                    f"{selected_area.data_availability.value.replace('_', ' ')}"
                                ).classes("workspace-overview-copy")
                                ui.label(f"Data availability · {availability_summary}").classes(
                                    "workspace-overview-copy"
                                )
                                ui.label(f"Validation status · {validation_summary}").classes(
                                    "workspace-overview-copy"
                                )
                                if area_status.dataset_count == 0:
                                    ui.label(
                                        "No datasets are recorded for this study area."
                                    ).classes("workspace-overview-copy")
                            ui.label(
                                "Catalog validation does not verify facility operations, "
                                "capacity, or real-world access."
                            ).classes("workspace-overview-copy")
                        if not area_readiness.metadata_unavailable:
                            _render_workspace_geographic_overview(
                                selected_area.study_area_id,
                                area_readiness.catalog_records,
                            )
                    else:
                        if areas:
                            render_empty_state(
                                "No eligible study area is available.",
                                "Configured study areas do not currently have validated "
                                "catalog datasets.",
                            )
                        else:
                            render_empty_state(
                                "No study areas are configured.",
                                "Configure a study area and add its dataset records "
                                "to the catalog.",
                            )
                    _render_workspace_modules()

    @ui.page("/data")
    def data_explorer_page(study_area_id: str | None = None) -> None:
        readiness = _load_readiness_snapshot()
        study_areas = readiness.study_areas
        selected_area = (
            next(
                (area for area in study_areas if area.study_area_id == study_area_id),
                None,
            )
            if study_area_id is not None
            else select_default_study_area(
                study_areas,
                readiness.catalog_records,
                get_settings().preferred_real_pilot_study_area_id,
            )
        )
        selected_study_area = selected_area.study_area_id if selected_area is not None else None
        study_area_options = {area.study_area_id: area.study_area_id for area in study_areas}
        selected_classification = (
            unambiguous_study_area_classification(
                selected_study_area,
                readiness.catalog_records,
            )
            if selected_study_area is not None
            else None
        )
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

        def run_synthetic() -> None:
            result = run_synthetic_pipeline()
            ui.notify(
                f"Synthetic pipeline completed: {result['dataset_count']} datasets.",
                type="positive",
            )
            ui.navigate.reload()

        with layout:
            render_app_navigation(toggle_navigation)
            with (
                ui.element("aside")
                .props('id="legacy-workspace-sidebar" aria-label="Legacy workspace navigation"')
                .classes("workspace-sidebar legacy-sidebar")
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
                            for label, icon, is_active in items:
                                if label == "Data Explorer":
                                    with (
                                        ui.link(target="/data")
                                        .props('aria-label="Data Explorer" aria-current="page"')
                                        .classes("workspace-nav-link workspace-nav-link-active")
                                    ):
                                        ui.icon(icon).classes("workspace-nav-icon").props(
                                            "aria-hidden=true"
                                        )
                                        ui.label(label).classes("workspace-nav-label")
                                elif label == "Accessibility":
                                    with (
                                        ui.link(target="/accessibility")
                                        .props('aria-label="Accessibility"')
                                        .classes("workspace-nav-link")
                                    ):
                                        ui.icon(icon).classes("workspace-nav-icon").props(
                                            "aria-hidden=true"
                                        )
                                        ui.label(label).classes("workspace-nav-label")
                                elif label == "Priority Areas":
                                    with (
                                        ui.link(target="/priority")
                                        .props('aria-label="Priority Intelligence"')
                                        .classes("workspace-nav-link")
                                    ):
                                        ui.icon(icon).classes("workspace-nav-icon").props(
                                            "aria-hidden=true"
                                        )
                                        ui.label("Priority Intelligence").classes(
                                            "workspace-nav-label"
                                        )
                                elif label == "Health Map":
                                    with (
                                        ui.link(target="/map")
                                        .props('aria-label="Health Map"')
                                        .classes("workspace-nav-link")
                                    ):
                                        ui.icon(icon).classes("workspace-nav-icon").props(
                                            "aria-hidden=true"
                                        )
                                        ui.label(label).classes("workspace-nav-label")
                                elif label == "Health Burden":
                                    with (
                                        ui.link(target="/health-burden")
                                        .props('aria-label="Health Burden"')
                                        .classes("workspace-nav-link")
                                    ):
                                        ui.icon(icon).classes("workspace-nav-icon").props(
                                            "aria-hidden=true"
                                        )
                                        ui.label(label).classes("workspace-nav-label")
                                elif label == "Health Priority":
                                    with (
                                        ui.link(target="/health-priority")
                                        .props('aria-label="Health Priority"')
                                        .classes("workspace-nav-link")
                                    ):
                                        ui.icon(icon).classes("workspace-nav-icon").props(
                                            "aria-hidden=true"
                                        )
                                        ui.label(label).classes("workspace-nav-label")
                                elif label == "AI Assistant":
                                    with (
                                        ui.link(target="/assistant")
                                        .props('aria-label="AI Assistant"')
                                        .classes("workspace-nav-link")
                                    ):
                                        ui.icon(icon).classes("workspace-nav-icon").props(
                                            "aria-hidden=true"
                                        )
                                        ui.label(label).classes("workspace-nav-label")
                                elif label == "Resource Planning":
                                    with (
                                        ui.link(target="/resource-planning")
                                        .props('aria-label="Resource Planning"')
                                        .classes("workspace-nav-link")
                                    ):
                                        ui.icon(icon).classes("workspace-nav-icon").props(
                                            "aria-hidden=true"
                                        )
                                        ui.label(label).classes("workspace-nav-label")
                                elif is_active:
                                    with (
                                        ui.link(target="/workspace")
                                        .props('aria-label="Overview"')
                                        .classes("workspace-nav-link")
                                    ):
                                        ui.icon(icon).classes("workspace-nav-icon").props(
                                            "aria-hidden=true"
                                        )
                                        ui.label(label).classes("workspace-nav-label")
                                else:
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
                        with (
                            ui.element("nav")
                            .props('aria-label="Breadcrumb"')
                            .classes("breadcrumbs")
                        ):
                            ui.label("Workspace")
                            ui.icon("chevron_right").props("aria-hidden=true")
                            ui.label("Data Explorer").classes("breadcrumb-current")
                    with ui.element("div").classes("workspace-topbar-end"):
                        ui.select(
                            study_area_options,
                            value=selected_study_area,
                            label="Study area",
                            on_change=lambda event: (
                                ui.navigate.to(f"/data?study_area_id={event.value}")
                                if event.value is not None
                                else None
                            ),
                        ).props("dense outlined").classes("data-study-selector")

                with ui.element("main").classes("workspace-content"):
                    render_page_heading(
                        "Data Explorer",
                        "Dataset catalog, provenance, and validation status.",
                    )
                    catalog = (
                        [
                            record
                            for record in readiness.catalog_records
                            if record.study_area_id == selected_study_area
                        ]
                        if selected_study_area is not None
                        else []
                    )
                    if readiness.metadata_unavailable:
                        ui.label(
                            "Study-area metadata is unavailable; imports are disabled."
                        ).classes("quality-copy")
                    elif selected_area is None:
                        selection_message = (
                            "The requested study area is not configured. "
                            "Choose a configured area before importing."
                            if study_area_id is not None
                            else "No eligible study area is selected. "
                            "Choose a configured area before importing."
                        )
                        ui.label(selection_message).classes("quality-copy")
                    else:
                        classification_text = (
                            (
                                "Real data"
                                if selected_classification == DataClassification.REAL
                                else "Synthetic demonstration"
                            )
                            if selected_classification is not None
                            else "classification requires explicit selection"
                        )
                        ui.label(
                            f"Upload target · {selected_study_area} · {classification_text}"
                        ).classes("data-import-context")
                    with ui.element("div").classes("data-toolbar"):
                        with ui.row().classes("data-toolbar-actions"):
                            ui.button(
                                "Run synthetic pipeline",
                                icon="play_arrow",
                                on_click=run_synthetic,
                            ).props("no-caps outline").classes("data-secondary-button")

                            if selected_classification is None:
                                classification_options = {
                                    DataClassification.REAL.value: "Real data",
                                    DataClassification.SYNTHETIC.value: ("Synthetic demonstration"),
                                }
                                classification_value = None
                            else:
                                classification_options = {
                                    selected_classification.value: (
                                        "Real data"
                                        if selected_classification == DataClassification.REAL
                                        else "Synthetic demonstration"
                                    )
                                }
                                classification_value = selected_classification.value
                            classification_select = ui.select(
                                classification_options,
                                value=classification_value,
                                label="Data classification",
                            ).props("dense outlined")
                            if selected_classification is not None:
                                classification_select.disable()

                            upload_in_progress = False

                            async def handle_upload(
                                event: UploadEventArguments,
                            ) -> None:
                                nonlocal upload_in_progress
                                if upload_in_progress:
                                    ui.notify(
                                        "An import is already in progress. Please wait.",
                                        type="warning",
                                    )
                                    return
                                upload_in_progress = True
                                upload_widget.disable()
                                imported = False
                                try:
                                    if readiness.metadata_unavailable:
                                        raise LocalImportError(
                                            "Study-area metadata is unavailable. "
                                            "Imports are disabled."
                                        )
                                    if selected_study_area is None:
                                        raise LocalImportError(
                                            "Select a configured study area before importing."
                                        )
                                    selected_classification_value = classification_select.value
                                    try:
                                        classification = DataClassification(
                                            str(selected_classification_value)
                                        )
                                    except ValueError:
                                        classification = None
                                    content = await event.file.read()
                                    await asyncio.to_thread(
                                        import_uploaded_dataset,
                                        event.file.name,
                                        content,
                                        selected_study_area,
                                        classification,
                                    )
                                    imported = True
                                except LocalImportError as error:
                                    ui.notify(error.user_message, type="negative")
                                except (OSError, RuntimeError, TypeError, ValueError):
                                    logger.exception("Local data import failed.")
                                    ui.notify(
                                        "Import failed because the file could not be "
                                        "processed or saved. Check the file and storage, "
                                        "then try again.",
                                        type="negative",
                                    )
                                finally:
                                    upload_widget.enable()
                                    upload_in_progress = False
                                if imported:
                                    ui.notify(
                                        "Data imported as downloaded; validation has "
                                        "not been assessed.",
                                        type="positive",
                                    )
                                    ui.navigate.reload()

                            upload_widget = (
                                ui.upload(
                                    label="Import data",
                                    auto_upload=True,
                                    on_upload=handle_upload,
                                )
                                .props("accept=.csv,.geojson,.json")
                                .classes("data-upload")
                            )
                            if selected_study_area is None:
                                upload_widget.disable()
                            ui.label(
                                "Imports are stored as downloaded and not validated. "
                                "Review provenance and classification before use."
                            ).classes("quality-copy")

                    catalog_rows = [
                        {
                            "Dataset": record.dataset_name,
                            "Study area": record.study_area_id,
                            "Source": record.source_organization,
                            "Classification": record.classification.value,
                            "Dataset status": record.availability_status.value,
                            "Validation status": record.validation_status.value,
                            "Records": (
                                str(record.record_count)
                                if record.record_count is not None
                                else "Unavailable"
                            ),
                        }
                        for record in catalog
                    ]
                    if catalog_rows:
                        ui.table(
                            columns=[
                                {"name": "Dataset", "label": "Dataset", "field": "Dataset"},
                                {
                                    "name": "Study area",
                                    "label": "Study area",
                                    "field": "Study area",
                                },
                                {"name": "Source", "label": "Source", "field": "Source"},
                                {
                                    "name": "Classification",
                                    "label": "Classification",
                                    "field": "Classification",
                                },
                                {
                                    "name": "Dataset status",
                                    "label": "Dataset status",
                                    "field": "Dataset status",
                                },
                                {
                                    "name": "Validation status",
                                    "label": "Validation status",
                                    "field": "Validation status",
                                },
                                {"name": "Records", "label": "Records", "field": "Records"},
                            ],
                            rows=catalog_rows,
                            row_key="Dataset",
                        ).classes("data-table").props("flat bordered")
                    else:
                        render_empty_state(
                            "No datasets available.",
                            "Run the synthetic pipeline or import local data.",
                        )

                    quality_reports: dict[str, dict[str, object]] = {}
                    filtered_quality_areas = (
                        [area for area in study_areas if area.study_area_id == selected_study_area]
                        if selected_study_area
                        else []
                    )
                    for area in filtered_quality_areas:
                        quality_path = study_area_directory(area.study_area_id) / "quality.json"
                        if quality_path.exists():
                            quality_reports.update(
                                json.loads(quality_path.read_text(encoding="utf-8"))
                            )
                    with ui.element("section").classes("quality-panel"):
                        ui.label("Quality inspection").classes("quality-heading")
                        if quality_reports:
                            for dataset_id, report in quality_reports.items():
                                if not isinstance(report, dict):
                                    continue
                                with ui.element("div").classes("quality-row"):
                                    ui.label(dataset_id).classes("quality-dataset")
                                    record_count = report.get("record_count")
                                    report_status = report.get("readiness_status", "loaded")
                                    if record_count is None:
                                        ui.label(str(report_status)).classes("quality-copy")
                                    else:
                                        ui.label(
                                            f"Records: {record_count} · Readiness: {report_status}"
                                        ).classes("quality-copy")
                        else:
                            ui.label("No quality reports loaded.").classes("quality-copy")

    @ui.page("/accessibility")
    def accessibility_page() -> None:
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

        readiness = _load_readiness_snapshot()
        selected_area = select_default_study_area(
            readiness.study_areas,
            readiness.catalog_records,
            get_settings().preferred_real_pilot_study_area_id,
        )
        selected_id = selected_area.study_area_id if selected_area is not None else None
        selected_classification = (
            study_area_classification_label(
                selected_id,
                readiness.catalog_records,
            )
            if selected_id is not None
            else "Data classification unavailable"
        )
        directory = study_area_directory(selected_id) if selected_id is not None else None
        configuration: AccessibilityConfiguration | None = None
        configuration_error: str | None = None
        facility_categories: tuple[str, ...] = ()
        if selected_area is not None and directory is not None:
            try:
                configuration = resolve_accessibility_configuration(selected_area)
                facility_categories = effective_facility_categories(
                    configuration,
                    available_facility_categories(directory),
                )
            except (OSError, RuntimeError, TypeError, ValueError) as error:
                configuration_error = str(error)
        persisted = (
            _load_persisted_accessibility_analysis(directory, selected_id, configuration)
            if (
                directory is not None
                and selected_id is not None
                and configuration is not None
            )
            else PersistedAccessibilityAnalysis(
                None,
                issue=(
                    configuration_error
                    or "No eligible study area has persisted analysis parameters."
                ),
            )
        )
        thresholds = (
            list(configuration.thresholds_minutes)
            if configuration is not None
            else []
        )
        initial_threshold = (
            30 if 30 in thresholds else (thresholds[0] if thresholds else 0)
        )
        if persisted.summary is not None:
            initial_threshold = next(
                (
                    value
                    for value in (30, *persisted.thresholds)
                    if value in thresholds
                ),
                initial_threshold,
            )
        initial_facility_types = (
            list(persisted.facility_types) if persisted.summary is not None else []
        )

        with layout:
            render_app_navigation(toggle_navigation)
            with (
                ui.element("aside")
                .props('id="legacy-workspace-sidebar" aria-label="Legacy workspace navigation"')
                .classes("workspace-sidebar legacy-sidebar")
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
                            for label, icon, is_active in items:
                                if label == "Accessibility":
                                    with (
                                        ui.link(target="/accessibility")
                                        .props('aria-label="Accessibility" aria-current="page"')
                                        .classes("workspace-nav-link workspace-nav-link-active")
                                    ):
                                        ui.icon(icon).classes("workspace-nav-icon").props(
                                            "aria-hidden=true"
                                        )
                                        ui.label(label).classes("workspace-nav-label")
                                elif label == "Data Explorer":
                                    with (
                                        ui.link(target="/data")
                                        .props('aria-label="Data Explorer"')
                                        .classes("workspace-nav-link")
                                    ):
                                        ui.icon(icon).classes("workspace-nav-icon").props(
                                            "aria-hidden=true"
                                        )
                                        ui.label(label).classes("workspace-nav-label")
                                elif label == "Priority Areas":
                                    with (
                                        ui.link(target="/priority")
                                        .props('aria-label="Priority Intelligence"')
                                        .classes("workspace-nav-link")
                                    ):
                                        ui.icon(icon).classes("workspace-nav-icon").props(
                                            "aria-hidden=true"
                                        )
                                        ui.label("Priority Intelligence").classes(
                                            "workspace-nav-label"
                                        )
                                elif label == "Health Map":
                                    with (
                                        ui.link(target="/map")
                                        .props('aria-label="Health Map"')
                                        .classes("workspace-nav-link")
                                    ):
                                        ui.icon(icon).classes("workspace-nav-icon").props(
                                            "aria-hidden=true"
                                        )
                                        ui.label(label).classes("workspace-nav-label")
                                elif label == "Health Burden":
                                    with (
                                        ui.link(target="/health-burden")
                                        .props('aria-label="Health Burden"')
                                        .classes("workspace-nav-link")
                                    ):
                                        ui.icon(icon).classes("workspace-nav-icon").props(
                                            "aria-hidden=true"
                                        )
                                        ui.label(label).classes("workspace-nav-label")
                                elif label == "Health Priority":
                                    with (
                                        ui.link(target="/health-priority")
                                        .props('aria-label="Health Priority"')
                                        .classes("workspace-nav-link")
                                    ):
                                        ui.icon(icon).classes("workspace-nav-icon").props(
                                            "aria-hidden=true"
                                        )
                                        ui.label(label).classes("workspace-nav-label")
                                elif label == "AI Assistant":
                                    with (
                                        ui.link(target="/assistant")
                                        .props('aria-label="AI Assistant"')
                                        .classes("workspace-nav-link")
                                    ):
                                        ui.icon(icon).classes("workspace-nav-icon").props(
                                            "aria-hidden=true"
                                        )
                                        ui.label(label).classes("workspace-nav-label")
                                elif label == "Resource Planning":
                                    with (
                                        ui.link(target="/resource-planning")
                                        .props('aria-label="Resource Planning"')
                                        .classes("workspace-nav-link")
                                    ):
                                        ui.icon(icon).classes("workspace-nav-icon").props(
                                            "aria-hidden=true"
                                        )
                                        ui.label(label).classes("workspace-nav-label")
                                elif is_active:
                                    with (
                                        ui.link(target="/workspace")
                                        .props('aria-label="Overview"')
                                        .classes("workspace-nav-link")
                                    ):
                                        ui.icon(icon).classes("workspace-nav-icon").props(
                                            "aria-hidden=true"
                                        )
                                        ui.label(label).classes("workspace-nav-label")
                                else:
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

            with ui.element("div").classes("workspace-main"):
                with ui.element("header").classes("workspace-topbar"):
                    ui.button(
                        "Menu",
                        icon="menu",
                        on_click=toggle_navigation,
                    ).props('aria-controls="workspace-sidebar" flat').classes(
                        "workspace-topbar-button"
                    )
                    if selected_area is not None and selected_id is not None:
                        ui.label(f"{selected_id} · {selected_classification}").classes(
                            "study-area-context"
                        )

                with ui.element("main").classes("workspace-content accessibility-content"):
                    render_page_heading(
                        "Accessibility",
                        "Modeled travel access to mapped healthcare facilities.",
                    )
                    if readiness.metadata_unavailable:
                        render_empty_state(
                            "Study-area metadata unavailable.",
                            "The default study area cannot be selected until its "
                            "metadata is readable.",
                        )
                    elif selected_area is None or selected_id is None or directory is None:
                        render_empty_state(
                            "No eligible study area is available.",
                            "Configure a non-unavailable study area with validated catalog data.",
                        )
                    else:
                        ui.label(f"Study area · {selected_id} · {selected_classification}").classes(
                            "accessibility-study-context"
                        )
                        if configuration_error is not None:
                            render_empty_state(
                                "Accessibility configuration unavailable.",
                                configuration_error,
                            )
                        elif selected_area.data_availability == DataAvailability.UNAVAILABLE:
                            render_empty_state(
                                "Selected study area is unavailable.",
                                "No accessibility results are displayed for an unavailable area.",
                            )
                        else:
                            assert configuration is not None
                            facility_options = {
                                category: category.replace("_", " ").title()
                                for category in facility_categories
                            }
                            for facility_type in initial_facility_types:
                                facility_options.setdefault(facility_type, facility_type)

                            with ui.expansion(
                                "Analysis configuration · "
                                f"{configuration.travel_mode.title()} · "
                                f"{configuration.metric_crs}",
                                icon="tune",
                            ).props("dense").classes(
                                "w-full hr-secondary-disclosure accessibility-config-disclosure"
                            ):
                                ui.label(
                                    "Analysis settings · "
                                    f"{configuration.travel_mode.title()} · "
                                    f"{configuration.metric_crs}"
                                ).classes("accessibility-study-context")
                                ui.label(
                                    f"Threshold options: {', '.join(map(str, thresholds))} minutes "
                                    f"({configuration.thresholds_source.replace('_', ' ')}). "
                                    "Road speeds: "
                                    f"{configuration.road_speed_profile_source.replace('_', ' ')}. "
                                    "Facility types: "
                                    f"{configuration.facility_categories_source.replace('_', ' ')}."
                                ).classes("text-caption")
                                if configuration.compatibility_defaults:
                                    ui.label(
                                        "Compatibility defaults in use: "
                                        + ", ".join(
                                            item.replace("_", " ")
                                            for item in configuration.compatibility_defaults
                                        )
                                        + "."
                                    ).classes("text-caption")

                            with ui.element("div").classes("accessibility-controls"):
                                threshold_select = ui.select(
                                    options=thresholds,
                                    value=initial_threshold,
                                    label="Coverage threshold (minutes)",
                                ).props("dense outlined")
                                facility_filter = ui.select(
                                    options=facility_options,
                                    value=initial_facility_types,
                                    multiple=True,
                                    label="Facility types",
                                ).props("dense outlined")
                                ui.label(
                                    "An empty facility selection includes the study area's "
                                    "configured categories."
                                    if configuration.facility_categories
                                    else "An empty facility selection includes all mapped "
                                    "dataset categories."
                                ).classes("quality-copy")

                            if persisted.summary is not None:
                                persisted_thresholds = ", ".join(
                                    str(value) for value in persisted.thresholds
                                )
                                persisted_facilities = (
                                    ", ".join(persisted.facility_types)
                                    or (
                                        ", ".join(configuration.facility_categories)
                                        if configuration.facility_categories
                                        else "all mapped dataset categories"
                                    )
                                )
                                ui.label(
                                    "Persisted analysis parameters: "
                                    f"{persisted_thresholds} minutes · "
                                    f"{persisted_facilities}."
                                ).classes("accessibility-analysis-context")
                            else:
                                ui.label(
                                    persisted.issue
                                    or "No persisted analysis parameters are available."
                                ).classes("accessibility-analysis-context")
                            pending_changes = (
                                ui.label("")
                                .props('role="status" aria-live="polite"')
                                .classes("accessibility-pending")
                            )
                            kpi_value_setters: dict[str, Callable[[str], object]] = {}
                            kpi_label_setters: dict[str, Callable[[str], object]] = {}
                            displayed_threshold = {"value": initial_threshold}

                            def update_kpis(threshold: int) -> bool:
                                if persisted.summary is None:
                                    return False
                                row = _coverage_row(persisted.summary, threshold)
                                if row is None:
                                    return False
                                coverage = _format_summary_number(
                                    row.get("coverage_percent"),
                                    1,
                                )
                                mean_seconds = row.get("weighted_mean_travel_time_s")
                                mean_time = (
                                    f"{float(mean_seconds) / 60:.1f} min"
                                    if isinstance(mean_seconds, (int, float))
                                    and not isinstance(mean_seconds, bool)
                                    and math.isfinite(float(mean_seconds))
                                    else "Unavailable"
                                )
                                values = {
                                    "population": _format_summary_number(
                                        persisted.summary.get("total_valid_population")
                                    ),
                                    "facilities": _format_summary_number(
                                        persisted.summary.get("selected_mapped_facility_count")
                                    ),
                                    "coverage": (
                                        f"{coverage}%" if coverage != "Unavailable" else coverage
                                    ),
                                    "mean_time": mean_time,
                                }
                                for key, value in values.items():
                                    if key in kpi_value_setters:
                                        kpi_value_setters[key](value)
                                if "coverage" in kpi_label_setters:
                                    kpi_label_setters["coverage"](f"{threshold}-minute coverage")
                                if "mean_time" in kpi_label_setters:
                                    kpi_label_setters["mean_time"](
                                        f"Mean travel time ({threshold}-minute threshold)"
                                    )
                                displayed_threshold["value"] = threshold
                                return True

                            def refresh_pending_state() -> None:
                                if persisted.summary is None:
                                    pending_changes.set_text(
                                        "Selector changes do not run analysis; "
                                        "no current persisted KPIs are available."
                                    )
                                    return
                                selected_threshold = int(threshold_select.value)
                                selected_facilities = _selected_facility_types(
                                    facility_filter.value
                                )
                                applied = _persisted_parameters_match(
                                    persisted,
                                    selected_threshold,
                                    selected_facilities,
                                )
                                if applied and update_kpis(selected_threshold):
                                    pending_changes.set_text(
                                        "Selected values are covered by the persisted "
                                        "analysis; no new analysis is needed."
                                    )
                                else:
                                    pending_changes.set_text(
                                        "Unapplied selector changes. KPIs still show "
                                        f"the persisted {displayed_threshold['value']}-minute "
                                        "result until you run a new analysis."
                                    )

                            threshold_select.on_value_change(lambda _: refresh_pending_state())
                            facility_filter.on_value_change(lambda _: refresh_pending_state())

                            analysis_feedback = (
                                ui.label("")
                                .props('role="status" aria-live="polite"')
                                .classes("accessibility-analysis-context")
                            )
                            run_button = (
                                ui.button(
                                    "Run analysis",
                                    icon="route",
                                )
                                .props("no-caps unelevated")
                                .classes("action-primary-button")
                            )
                            analysis_running = False

                            async def run_analysis() -> None:
                                nonlocal analysis_running
                                if analysis_running:
                                    return
                                try:
                                    selected_threshold, selected_facilities = (
                                        _validate_accessibility_run_parameters(
                                            threshold_select.value,
                                            facility_filter.value,
                                            tuple(thresholds),
                                            set(facility_options),
                                        )
                                    )
                                except ValueError as error:
                                    analysis_feedback.set_text(str(error))
                                    ui.notify(str(error), type="negative")
                                    return

                                analysis_running = True
                                run_button.disable()
                                run_button.set_text("Running analysis…")
                                run_button.props("loading")
                                analysis_feedback.set_text(
                                    "Running accessibility analysis. This may take a few minutes."
                                )
                                ui.notify("Accessibility analysis started.", type="info")
                                analysis_stage = "service execution"
                                try:
                                    summary = await asyncio.to_thread(
                                        run_accessibility,
                                        selected_id,
                                        str(directory),
                                        (selected_threshold,),
                                        selected_facilities,
                                    )
                                    analysis_stage = "summary persistence"
                                    (directory / "accessibility-summary.json").write_text(
                                        json.dumps(summary, indent=2),
                                        encoding="utf-8",
                                    )
                                except (OSError, TypeError, ValueError, RuntimeError):
                                    logger.exception(
                                        "Accessibility analysis failed: stage=%s "
                                        "study_area_id=%s threshold_minutes=%s "
                                        "facility_types=%s",
                                        analysis_stage,
                                        selected_id,
                                        selected_threshold,
                                        ",".join(selected_facilities) or "all",
                                    )
                                    message = (
                                        "Analysis failed. Verify the study-area datasets "
                                        "are complete and readable, then retry."
                                    )
                                    analysis_feedback.set_text(message)
                                    ui.notify(
                                        message,
                                        type="negative",
                                    )
                                    return
                                finally:
                                    analysis_running = False
                                    run_button.enable()
                                    run_button.set_text("Run analysis")
                                    run_button.props(remove="loading")
                                analysis_feedback.set_text(
                                    "Analysis complete. Refreshing persisted results."
                                )
                                ui.notify("Accessibility analysis complete.", type="positive")
                                ui.navigate.reload()

                            run_button.on_click(run_analysis)

                            summary = persisted.summary
                            if summary is not None:
                                coverage_rows_value = summary.get("coverage")
                                coverage_rows = (
                                    [
                                        cast(dict[str, object], row)
                                        for row in coverage_rows_value
                                        if isinstance(row, dict)
                                    ]
                                    if isinstance(coverage_rows_value, list)
                                    else []
                                )
                                displayed = (
                                    30
                                    if 30 in persisted.thresholds
                                    else (
                                        persisted.thresholds[0]
                                        if persisted.thresholds
                                        else initial_threshold
                                    )
                                )
                                if not update_kpis(displayed):
                                    render_empty_state(
                                        "Persisted coverage summary unavailable.",
                                        "The saved analysis has no coverage row for "
                                        "its recorded threshold.",
                                    )
                                else:
                                    with ui.element("div").classes("accessibility-kpis"):
                                        for key, label in (
                                            ("population", "Total population"),
                                            ("facilities", "Mapped facilities"),
                                            (
                                                "coverage",
                                                f"{displayed}-minute coverage",
                                            ),
                                            (
                                                "mean_time",
                                                "Mean travel time",
                                            ),
                                        ):
                                            with ui.element("div").classes("accessibility-kpi"):
                                                label_element = ui.label(label).classes(
                                                    "quality-copy"
                                                )
                                                value_element = ui.label("Unavailable").classes(
                                                    "accessibility-kpi-value"
                                                )
                                                kpi_label_setters[key] = label_element.set_text
                                                kpi_value_setters[key] = value_element.set_text
                                    refresh_pending_state()
                                    if persisted.evidence is not None:
                                        render_accessibility_context(
                                            persisted.evidence,
                                            threshold_minutes=displayed,
                                            heading="Persisted analysis context",
                                        )
                                    else:
                                        ui.label(
                                            "Analytical provenance is incomplete or inconsistent "
                                            "for this persistence summary; the values above "
                                            "are not presented as a fully contextualized result."
                                        ).classes("hmap-banner-warn")

                                    with ui.element("div").classes("accessibility-layout"):
                                        boundary_geojson, facilities, center, boundary_notice = (
                                            _load_accessibility_map_data(directory)
                                        )
                                        if center is None:
                                            ui.label(
                                                "Accessibility map unavailable because "
                                                "no valid boundary or facility locations "
                                                "could be loaded."
                                            ).classes("quality-copy")
                                        else:
                                            map_widget = ui.leaflet(
                                                center=center,
                                                zoom=8,
                                            ).classes("accessibility-map")
                                            configure_basemap(map_widget)
                                            map_widget.run_map_method(
                                                "scrollWheelZoom.disable",
                                            )
                                            _add_accessibility_map_layers(
                                                map_widget,
                                                boundary_geojson,
                                                facilities,
                                            )
                                        if boundary_notice is not None:
                                            ui.label(boundary_notice).classes("quality-copy")

                                        with ui.element("section").classes("quality-panel"):
                                            ui.label("Persisted coverage thresholds").classes(
                                                "quality-heading"
                                            )
                                            for row in coverage_rows:
                                                threshold_value = row.get("threshold_min")
                                                coverage_value = _format_summary_number(
                                                    row.get("coverage_percent"),
                                                    1,
                                                )
                                                with ui.element("div").classes("quality-row"):
                                                    ui.label(f"{threshold_value} minutes").classes(
                                                        "quality-dataset"
                                                    )
                                                    ui.label(
                                                        f"{coverage_value}% covered"
                                                        if coverage_value != "Unavailable"
                                                        else coverage_value
                                                    ).classes("quality-copy")
                            else:
                                render_empty_state(
                                    (
                                        "Stored accessibility analysis is stale or lacks "
                                        "provenance."
                                        if persisted.stale
                                        else "No current accessibility analysis available."
                                    ),
                                    (
                                        persisted.issue
                                        if persisted.issue
                                        else "Run analysis explicitly after selecting parameters."
                                    ),
                                )

    @ui.page("/priority")
    def priority_page(
        study_area_id: str | None = None,
        threshold_minutes: int = 30,
    ) -> None:
        apply_theme()
        readiness = _load_readiness_snapshot()
        areas = readiness.study_areas
        options = {area.study_area_id: area.study_area_id for area in areas}
        selected_area = (
            next(
                (area for area in areas if area.study_area_id == study_area_id),
                None,
            )
            if study_area_id is not None
            else select_default_study_area(
                areas,
                readiness.catalog_records,
                get_settings().preferred_real_pilot_study_area_id,
            )
        )
        selected_id = selected_area.study_area_id if selected_area is not None else None
        selected_classification = (
            study_area_classification_label(
                selected_id,
                readiness.catalog_records,
            )
            if selected_id is not None
            else "Data classification unavailable"
        )
        invalid_requested_area = study_area_id is not None and selected_area is None
        thresholds = (15, 30, 45, 60, 90, 120)
        selected_threshold = threshold_minutes if threshold_minutes in thresholds else 30
        navigation_toggled = False
        layout = ui.element("div").classes("workspace-shell")

        def toggle_navigation() -> None:
            nonlocal navigation_toggled
            navigation_toggled = not navigation_toggled
            if navigation_toggled:
                layout.classes(add="navigation-toggled")
            else:
                layout.classes(remove="navigation-toggled")

        def navigate_with_selection(area_id: str, minutes: int) -> None:
            query = urlencode(
                {
                    "study_area_id": area_id,
                    "threshold_minutes": minutes,
                }
            )
            ui.navigate.to(f"/priority?{query}")

        with layout:
            render_app_navigation(toggle_navigation)
            with (
                ui.element("aside")
                .props('id="legacy-workspace-sidebar" aria-label="Legacy workspace navigation"')
                .classes("workspace-sidebar legacy-sidebar")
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
                            for label, icon, is_active in items:
                                if label == "Priority Areas":
                                    with (
                                        ui.link(target="/priority")
                                        .props(
                                            'aria-label="Priority Intelligence" aria-current="page"'
                                        )
                                        .classes("workspace-nav-link workspace-nav-link-active")
                                    ):
                                        ui.icon(icon).classes("workspace-nav-icon").props(
                                            "aria-hidden=true"
                                        )
                                        ui.label("Priority Intelligence").classes(
                                            "workspace-nav-label"
                                        )
                                elif label == "Accessibility":
                                    with (
                                        ui.link(target="/accessibility")
                                        .props('aria-label="Accessibility"')
                                        .classes("workspace-nav-link")
                                    ):
                                        ui.icon(icon).classes("workspace-nav-icon").props(
                                            "aria-hidden=true"
                                        )
                                        ui.label(label).classes("workspace-nav-label")
                                elif label == "Data Explorer":
                                    with (
                                        ui.link(target="/data")
                                        .props('aria-label="Data Explorer"')
                                        .classes("workspace-nav-link")
                                    ):
                                        ui.icon(icon).classes("workspace-nav-icon").props(
                                            "aria-hidden=true"
                                        )
                                        ui.label(label).classes("workspace-nav-label")
                                elif label == "Health Map":
                                    with (
                                        ui.link(target="/map")
                                        .props('aria-label="Health Map"')
                                        .classes("workspace-nav-link")
                                    ):
                                        ui.icon(icon).classes("workspace-nav-icon").props(
                                            "aria-hidden=true"
                                        )
                                        ui.label(label).classes("workspace-nav-label")
                                elif label == "Health Burden":
                                    with (
                                        ui.link(target="/health-burden")
                                        .props('aria-label="Health Burden"')
                                        .classes("workspace-nav-link")
                                    ):
                                        ui.icon(icon).classes("workspace-nav-icon").props(
                                            "aria-hidden=true"
                                        )
                                        ui.label(label).classes("workspace-nav-label")
                                elif label == "Health Priority":
                                    with (
                                        ui.link(target="/health-priority")
                                        .props('aria-label="Health Priority"')
                                        .classes("workspace-nav-link")
                                    ):
                                        ui.icon(icon).classes("workspace-nav-icon").props(
                                            "aria-hidden=true"
                                        )
                                        ui.label(label).classes("workspace-nav-label")
                                elif label == "AI Assistant":
                                    with (
                                        ui.link(target="/assistant")
                                        .props('aria-label="AI Assistant"')
                                        .classes("workspace-nav-link")
                                    ):
                                        ui.icon(icon).classes("workspace-nav-icon").props(
                                            "aria-hidden=true"
                                        )
                                        ui.label(label).classes("workspace-nav-label")
                                elif label == "Resource Planning":
                                    with (
                                        ui.link(target="/resource-planning")
                                        .props('aria-label="Resource Planning"')
                                        .classes("workspace-nav-link")
                                    ):
                                        ui.icon(icon).classes("workspace-nav-icon").props(
                                            "aria-hidden=true"
                                        )
                                        ui.label(label).classes("workspace-nav-label")
                                elif is_active:
                                    with (
                                        ui.link(target="/workspace")
                                        .props('aria-label="Overview"')
                                        .classes("workspace-nav-link")
                                    ):
                                        ui.icon(icon).classes("workspace-nav-icon").props(
                                            "aria-hidden=true"
                                        )
                                        ui.label(label).classes("workspace-nav-label")
                                else:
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

            with ui.element("div").classes("workspace-main"):
                with ui.element("header").classes("workspace-topbar"):
                    ui.button(
                        "Menu",
                        icon="menu",
                        on_click=toggle_navigation,
                    ).props('aria-controls="workspace-sidebar" flat').classes(
                        "workspace-topbar-button"
                    )
                    ui.label("Priority Intelligence").classes("mobile-brand")

                with ui.element("main").classes("workspace-content priority-content"):
                    render_page_heading(
                        "Priority Intelligence",
                        "Cell-level screening of modeled access to mapped facilities.",
                    )
                    with ui.row().classes("priority-controls"):
                        if options:
                            ui.select(
                                options,
                                value=selected_id,
                                label="Study area",
                                on_change=lambda event: navigate_with_selection(
                                    str(event.value),
                                    selected_threshold,
                                ),
                            ).props("dense outlined").classes("data-study-selector")
                        if selected_id is not None:
                            ui.select(
                                {value: f"{value} minutes" for value in thresholds},
                                value=selected_threshold,
                                label="Modeled threshold",
                                on_change=lambda event: navigate_with_selection(
                                    str(selected_id),
                                    int(event.value),
                                ),
                            ).props("dense outlined").classes("priority-threshold")

                    if readiness.metadata_unavailable:
                        render_empty_state(
                            "Study-area metadata unavailable.",
                            "A study area cannot be selected until its metadata is readable.",
                        )
                    elif invalid_requested_area:
                        render_empty_state(
                            "Requested study area is not configured.",
                            "Choose a configured study area to view its persisted "
                            "screening results.",
                        )
                    elif selected_area is None or selected_id is None:
                        render_empty_state(
                            "No eligible study area is available.",
                            "Configure a non-unavailable study area with validated catalog data.",
                        )
                    elif selected_area.data_availability == DataAvailability.UNAVAILABLE:
                        ui.label(f"Study area · {selected_id} · {selected_classification}").classes(
                            "priority-study-context"
                        )
                        render_empty_state(
                            "Selected study area is unavailable.",
                            "No persisted screening results are displayed for an unavailable area.",
                        )
                    else:
                        ui.label(f"Study area · {selected_id} · {selected_classification}").classes(
                            "priority-study-context"
                        )
                        equity_readiness = get_equity_status(selected_id)
                        if equity_readiness["status"] != "ready":
                            with ui.element("section").classes("priority-notice"):
                                ui.label(
                                    str(
                                        equity_readiness.get(
                                            "reason",
                                            "Results are unavailable.",
                                        )
                                    )
                                ).classes("priority-notice-copy")
                                if equity_readiness.get("reason") == (
                                    "Run the accessibility analysis to persist cell-level results."
                                ):

                                    async def generate_results() -> None:
                                        ui.notify(
                                            "Generating modeled accessibility results.",
                                            type="info",
                                        )
                                        try:
                                            await asyncio.to_thread(
                                                run_accessibility,
                                                selected_id,
                                                str(study_area_directory(selected_id)),
                                            )
                                        except (OSError, RuntimeError, ValueError) as error:
                                            ui.notify(
                                                f"Analysis failed: {error}",
                                                type="negative",
                                            )
                                            return
                                        ui.navigate.reload()

                                    ui.button(
                                        "Generate cell-level results",
                                        icon="play_arrow",
                                        on_click=generate_results,
                                    ).props("no-caps unelevated").classes("action-primary-button")
                        else:
                            summary = get_equity_summary(selected_id)
                            if summary["status"] != "ready":
                                ui.label(
                                    str(summary.get("reason", "Screening is unavailable."))
                                ).classes("priority-notice-copy")
                            else:
                                rows = cast(
                                    list[dict[str, object]],
                                    summary["thresholds"],
                                )
                                selected_row = next(
                                    (
                                        row
                                        for row in rows
                                        if row["threshold_min"] == selected_threshold
                                    ),
                                    rows[0],
                                )
                                components = cast(
                                    dict[str, dict[str, float]],
                                    selected_row["components"],
                                )
                                priority_score = cast(
                                    float | None,
                                    selected_row["priority_score"],
                                )
                                affected = sum(
                                    values["population"]
                                    for key, values in components.items()
                                    if key != "reachable_within_threshold"
                                )
                                eligible_population = cast(
                                    float,
                                    summary["eligible_population"],
                                )
                                cell_count = cast(int, summary["unit_count"])
                                with ui.element("div").classes("priority-kpis"):
                                    for label, value, note in (
                                        (
                                            "Modeled access-priority score",
                                            (
                                                f"{priority_score:.1f}/100"
                                                if priority_score is not None
                                                else "Insufficient data"
                                            ),
                                            "Population not demonstrated within modeled threshold",
                                        ),
                                        (
                                            "Population potentially affected",
                                            f"{affected:,.0f}",
                                            (
                                                "Modeled population across three "
                                                "non-covered components"
                                            ),
                                        ),
                                        (
                                            "Eligible modeled population",
                                            f"{eligible_population:,.0f}",
                                            "Positive population in valid demand cells",
                                        ),
                                        (
                                            "Demand raster cells",
                                            f"{cell_count:,}",
                                            "Cell screening units; not administrative areas",
                                        ),
                                    ):
                                        with ui.element("section").classes("priority-kpi"):
                                            ui.label(label).classes("quality-copy")
                                            ui.label(value).classes("priority-kpi-value")
                                            ui.label(note).classes("priority-kpi-note")

                                evidence = load_accessibility_evidence(selected_id)
                                if evidence is not None:
                                    selected_components = cast(
                                        dict[str, dict[str, float]],
                                        selected_row["components"],
                                    )
                                    render_accessibility_context(
                                        evidence,
                                        threshold_minutes=selected_threshold,
                                        coverage_percent=cast(
                                            float | None,
                                            selected_row["coverage_percent"],
                                        ),
                                        covered_population=selected_components[
                                            "reachable_within_threshold"
                                        ]["population"],
                                        population_outside_threshold=affected,
                                        coverage_note=(
                                            "Coverage and the population complement are recomputed "
                                            "from the same verified persisted accessibility cells "
                                            "used by this screening view."
                                        ),
                                        heading="Screening analysis context",
                                    )
                                else:
                                    ui.label(
                                        "Analytical provenance is unavailable or inconsistent; "
                                        "the screening values above are not presented as a "
                                        "fully contextualized result."
                                    ).classes("hmap-banner-warn")

                                with ui.element("div").classes("priority-workspace"):
                                    with ui.element("section").classes("priority-map-panel"):
                                        ui.label("Population-raster-cell screening map").classes(
                                            "quality-heading"
                                        )
                                        ui.label(
                                            "Colors show modeled threshold component, "
                                            "not healthcare deprivation."
                                        ).classes("quality-copy")
                                        cell_path = (
                                            study_area_directory(selected_id)
                                            / "accessibility-cells.parquet"
                                        )
                                        cell_frame = gpd.read_parquet(cell_path).to_crs("EPSG:4326")
                                        boundary = gpd.read_file(
                                            study_area_directory(selected_id)
                                            / "administrative.geojson"
                                        ).to_crs("EPSG:4326")
                                        center = boundary.geometry.union_all().centroid
                                        map_widget = ui.leaflet(
                                            center=(center.y, center.x),
                                            zoom=8,
                                        ).classes("priority-map")
                                        configure_basemap(map_widget)
                                        map_widget.generic_layer(
                                            name="geoJSON",
                                            args=[
                                                json.loads(boundary.to_json()),
                                                {
                                                    "style": {
                                                        "color": "#134E4A",
                                                        "weight": 2,
                                                        "fillOpacity": 0.02,
                                                    },
                                                },
                                            ],
                                        )
                                        colors = {
                                            "reachable_within_threshold": "#0F766E",
                                            "reachable_beyond_threshold": "#D97706",
                                            "network_unreachable": "#64748B",
                                            "unsnapped_or_unconnected": "#94A3B8",
                                        }
                                        map_features = []
                                        for _, cell_row in cell_frame.iterrows():
                                            status = str(cell_row["reachability_status"])
                                            travel_time = cell_row["total_travel_time_s"]
                                            if status == "reachable":
                                                component = (
                                                    "reachable_within_threshold"
                                                    if float(travel_time) <= selected_threshold * 60
                                                    else "reachable_beyond_threshold"
                                                )
                                            elif status == "unreachable":
                                                component = "network_unreachable"
                                            else:
                                                component = "unsnapped_or_unconnected"
                                            tooltip = (
                                                f"<strong>Population cell</strong><br>"
                                                f"ID: {html.escape(str(cell_row['cell_id']))}<br>"
                                                f"Population: "
                                                f"{float(cell_row['population']):,.1f}<br>"
                                                f"Modeled travel time: "
                                                f"{float(travel_time) / 60:.1f} min"
                                                if travel_time is not None
                                                else (
                                                    f"<strong>Population cell</strong><br>"
                                                    f"ID: "
                                                    f"{html.escape(str(cell_row['cell_id']))}<br>"
                                                    f"Population: "
                                                    f"{float(cell_row['population']):,.1f}<br>"
                                                    f"Modeled travel time: unavailable "
                                                    f"({html.escape(status)})"
                                                )
                                            )
                                            map_features.append(
                                                {
                                                    "type": "Feature",
                                                    "geometry": cell_row.geometry.__geo_interface__,
                                                    "properties": {
                                                        "component": component,
                                                        "tooltip": tooltip,
                                                    },
                                                }
                                            )
                                        features_json = json.dumps(
                                            {
                                                "type": "FeatureCollection",
                                                "features": map_features,
                                            },
                                            separators=(",", ":"),
                                        ).replace("<", "\\u003c")
                                        map_layer_expression = (
                                            "L.geoJSON("
                                            + features_json
                                            + ", {style: function(feature) { "
                                            + "return {color: '#FFFFFF', weight: 0.5, "
                                            + "fillColor: "
                                            + "({reachable_within_threshold: '#0F766E', "
                                            + "reachable_beyond_threshold: '#D97706', "
                                            + "network_unreachable: '#64748B', "
                                            + "unsnapped_or_unconnected: '#94A3B8'}"
                                            + "[feature.properties.component] || '#94A3B8'), "
                                            + "fillOpacity: 0.72}; }, "
                                            + "onEachFeature: function(feature, layer) { "
                                            + "layer.bindTooltip(feature.properties.tooltip, "
                                            + "{sticky: true}); }})"
                                        )
                                        map_widget.on(
                                            "init",
                                            lambda _: map_widget.run_map_method(
                                                ":addLayer",
                                                map_layer_expression,
                                            ),
                                        )
                                        with ui.row().classes("priority-legend"):
                                            for label, color in (
                                                (
                                                    "Within threshold",
                                                    colors["reachable_within_threshold"],
                                                ),
                                                (
                                                    "Beyond threshold",
                                                    colors["reachable_beyond_threshold"],
                                                ),
                                                (
                                                    "Network-unreachable",
                                                    colors["network_unreachable"],
                                                ),
                                                ("Unsnapped", colors["unsnapped_or_unconnected"]),
                                            ):
                                                with ui.row().classes("priority-legend-item"):
                                                    ui.element("span").style(
                                                        f"background: {color}"
                                                    ).classes("priority-legend-swatch")
                                                    ui.label(label).classes("quality-copy")

                                    with ui.element("section").classes("priority-components-panel"):
                                        ui.label(
                                            f"Population components - {selected_threshold} minutes"
                                        ).classes("quality-heading")
                                        for component_key, label in (
                                            (
                                                "reachable_within_threshold",
                                                "Reachable within threshold",
                                            ),
                                            (
                                                "reachable_beyond_threshold",
                                                "Reachable beyond threshold",
                                            ),
                                            (
                                                "network_unreachable",
                                                "Network-unreachable",
                                            ),
                                            (
                                                "unsnapped_or_unconnected",
                                                "Unsnapped or unconnected",
                                            ),
                                        ):
                                            values = components[component_key]
                                            with ui.element("div").classes(
                                                "priority-component-row"
                                            ):
                                                ui.label(label).classes("priority-component-label")
                                                ui.label(
                                                    f"{values['population']:,.1f} "
                                                    f"({values['percentage']:.2f}%)"
                                                ).classes("priority-component-value")
                                        component_population = cast(
                                            float,
                                            selected_row["eligible_population"],
                                        )
                                        ui.label(
                                            "Components reconcile to "
                                            f"{component_population:,.1f} "
                                            "modeled people."
                                        ).classes("priority-reconciliation")

                                with ui.element("section").classes("priority-sensitivity-panel"):
                                    ui.label("Threshold sensitivity").classes("quality-heading")
                                    ui.echart(
                                        {
                                            "tooltip": {"trigger": "axis"},
                                            "legend": {
                                                "data": [
                                                    "Modeled coverage",
                                                    "Population not demonstrated",
                                                ],
                                                "top": 0,
                                                "left": "center",
                                                "itemGap": 16,
                                            },
                                            "grid": {
                                                "left": 44,
                                                "right": 20,
                                                "top": 52,
                                                "bottom": 48,
                                            },
                                            "xAxis": {
                                                "type": "category",
                                                "data": [str(row["threshold_min"]) for row in rows],
                                                "name": "Minutes",
                                                "nameLocation": "middle",
                                                "nameGap": 26,
                                            },
                                            "yAxis": {
                                                "type": "value",
                                                "min": 0,
                                                "max": 100,
                                                "name": "%",
                                            },
                                            "series": [
                                                {
                                                    "name": "Modeled coverage",
                                                    "type": "line",
                                                    "data": [
                                                        row["coverage_percent"] for row in rows
                                                    ],
                                                },
                                                {
                                                    "name": "Population not demonstrated",
                                                    "type": "line",
                                                    "data": [row["priority_score"] for row in rows],
                                                },
                                            ],
                                        }
                                    ).classes("priority-chart")

                                admin_comparison = cast(
                                    dict[str, object],
                                    summary["administrative_comparison"],
                                )
                                quality = cast(
                                    dict[str, object],
                                    summary["data_quality"],
                                )
                                out_of_area_population = quality.get("out_of_area_population")
                                out_of_area_population_label = (
                                    f"{out_of_area_population:,.1f}"
                                    if isinstance(out_of_area_population, (int, float))
                                    else "Not reported"
                                )
                                with ui.element("div").classes("priority-detail-grid"):
                                    with ui.element("section").classes(
                                        "quality-panel priority-quality-panel"
                                    ):
                                        ui.label("Data quality and spatial scope").classes(
                                            "quality-heading"
                                        )
                                        for label, value in (
                                            (
                                                "Source classification",
                                                str(
                                                    equity_readiness.get(
                                                        "data_classification",
                                                        "Unknown",
                                                    )
                                                ),
                                            ),
                                            (
                                                "Valid positive raster cells",
                                                str(
                                                    quality.get(
                                                        "processed_positive_demand_cell_count",
                                                        "Not reported",
                                                    )
                                                ),
                                            ),
                                            (
                                                "Observed zero cells",
                                                str(
                                                    quality.get(
                                                        "observed_zero_pixel_count",
                                                        quality.get(
                                                            "observed_zero_cell_count",
                                                            "Not reported",
                                                        ),
                                                    )
                                                ),
                                            ),
                                            (
                                                "Nodata pixels in raster source",
                                                str(
                                                    quality.get(
                                                        "nodata_pixel_count",
                                                        "Not reported",
                                                    )
                                                ),
                                            ),
                                            (
                                                "Invalid population records or pixels",
                                                str(
                                                    quality.get(
                                                        "invalid_population_cell_count",
                                                        quality.get(
                                                            "invalid_pixel_count",
                                                            "Not reported",
                                                        ),
                                                    )
                                                ),
                                            ),
                                            (
                                                "Invalid geometries",
                                                str(
                                                    quality.get(
                                                        "invalid_geometry_cell_count",
                                                        "Not reported",
                                                    )
                                                ),
                                            ),
                                            (
                                                "Population outside study boundary (excluded)",
                                                out_of_area_population_label,
                                            ),
                                            (
                                                "Population allocation assumption",
                                                str(
                                                    quality.get(
                                                        "cell_population_allocation",
                                                        "Not reported",
                                                    )
                                                ),
                                            ),
                                            (
                                                "Administrative polygons",
                                                str(
                                                    admin_comparison.get(
                                                        "available_unit_count",
                                                        "Unavailable",
                                                    )
                                                ),
                                            ),
                                        ):
                                            with ui.element("div").classes("priority-quality-row"):
                                                ui.label(label).classes("quality-copy")
                                                ui.label(value).classes("priority-quality-value")
                                        ui.label(str(admin_comparison["reason"])).classes(
                                            "priority-notice-copy"
                                        )
                                    with ui.element("section").classes(
                                        "quality-panel priority-method-panel"
                                    ):
                                        ui.label("Method and limitations").classes(
                                            "quality-heading"
                                        )
                                        for text in (
                                            (
                                                "Coverage = 100 * modeled population "
                                                "reachable within threshold / eligible population."
                                            ),
                                            (
                                                "Priority score = 100 - coverage; no "
                                                "weights or cross-area normalization."
                                            ),
                                            (
                                                "This is raster-cell screening, not an "
                                                "administrative-area equity ranking."
                                            ),
                                            (
                                                "Mapped facilities may be incomplete "
                                                "and are not confirmed operational or "
                                                "capacity-available."
                                            ),
                                            (
                                                "Road times use assumed speeds; "
                                                "network-unreachable and unsnapped do "
                                                "not prove lack of real-world access."
                                            ),
                                        ):
                                            ui.label(text).classes("priority-method-copy")

    @ui.page("/status")
    def technical_status_page() -> None:
        readiness = _load_readiness_snapshot()
        settings = get_settings()
        apply_theme()
        with ui.element("header").classes("diagnostics-header"):
            with ui.element("div").classes("diagnostics-header-inner"):
                render_brand_lockup()
                ui.link("Back to workspace", "/workspace").classes("text-link")
        with ui.element("main").classes("diagnostics-main"):
            render_page_heading(
                "Technical status",
                "Application liveness and catalog readiness are reported separately.",
            )
            with ui.element("div").classes("diagnostics-table"):
                _render_diagnostics_row(
                    "Web application",
                    "NiceGUI interface served by the FastAPI application.",
                    "Available",
                    "available",
                )
                _render_diagnostics_row(
                    "API liveness",
                    "GET /api/health reports process liveness only; it does not "
                    "check data readiness.",
                    "Check separately",
                    "neutral",
                )
                _render_diagnostics_row(
                    "Runtime environment",
                    settings.app_environment,
                    "Configured",
                    "available",
                )
                _render_diagnostics_row(
                    "Configured study areas",
                    (
                        "Study-area configuration records."
                        if readiness.status is not None
                        else "Metadata could not be read; count is unavailable."
                    ),
                    (
                        str(readiness.status.study_area_count)
                        if readiness.status is not None
                        else "Unavailable"
                    ),
                    "neutral",
                )
                _render_diagnostics_row(
                    "Validated catalog datasets",
                    (
                        "Catalog validation is not confirmation of operational service or capacity."
                        if readiness.status is not None
                        else "Metadata could not be read; count is unavailable."
                    ),
                    (
                        f"{readiness.status.validated_dataset_count} of "
                        f"{readiness.status.dataset_count}"
                        if readiness.status is not None
                        else "Unavailable"
                    ),
                    "neutral",
                )
                _render_diagnostics_row(
                    "Real datasets",
                    "Catalog records classified as real; source limitations still apply.",
                    (
                        str(readiness.status.real_dataset_count)
                        if readiness.status is not None
                        else "Unavailable"
                    ),
                    "neutral",
                )
                _render_diagnostics_row(
                    "Synthetic datasets",
                    "Fictional demonstration records; not for real-world planning.",
                    (
                        str(readiness.status.synthetic_dataset_count)
                        if readiness.status is not None
                        else "Unavailable"
                    ),
                    "neutral",
                )
                _render_diagnostics_row(
                    "Data readiness",
                    _readiness_summary(readiness),
                    _readiness_state(readiness),
                    "neutral",
                )
                _render_diagnostics_row(
                    "Accessibility Analysis",
                    "Modeled travel-time analysis; requires suitable inputs and does "
                    "not verify service availability.",
                    "Implemented; input-dependent",
                    "neutral",
                )
                _render_diagnostics_row(
                    "Priority Intelligence",
                    "Population-cell access screening; requires current persisted "
                    "accessibility results.",
                    "Implemented; input-dependent",
                    "neutral",
                )
                _render_diagnostics_row(
                    "Resource Planning",
                    "Optimization over compatible persisted artifacts; selected sites "
                    "are hypothetical.",
                    "Implemented; input-dependent",
                    "neutral",
                )
                _render_diagnostics_row(
                    "Authentication and clinical workflows",
                    "Not implemented; do not use this application for patient records.",
                    "Not implemented",
                    "neutral",
                )
            with ui.row().classes("diagnostics-actions"):
                ui.link("Check API liveness", "/api/health").classes("action-link action-secondary")

    register_map_center_page()
    register_health_burden_page()
    register_health_priority_page()
    register_assistant_page()
    register_resource_planning_page()


def _render_diagnostics_row(
    label: str,
    description: str,
    state: str,
    state_kind: str,
) -> None:
    with ui.element("div").classes("diagnostics-row"):
        ui.label(label).classes("diagnostics-label")
        ui.label(description).classes("diagnostics-copy")
        ui.label(state).classes(f"diagnostics-state diagnostics-state-{state_kind}")
