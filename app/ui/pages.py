"""Public, workspace, and diagnostics pages."""

import asyncio
import hashlib
import html
import json
from pathlib import Path
from typing import cast
from urllib.parse import urlencode

import geopandas as gpd
from nicegui import ui
from nicegui.events import UploadEventArguments

from app.config import get_settings
from app.data_engineering.catalog import (
    list_catalog,
    list_study_areas,
    save_catalog_records,
)
from app.data_engineering.ingestion import import_local_geodata
from app.data_engineering.pipeline import run_synthetic_pipeline
from app.data_engineering.schemas import (
    DataClassification,
    DatasetCatalogRecord,
    DatasetStatus,
    ValidationStatus,
)
from app.data_engineering.storage import study_area_directory
from app.equity.service import (
    get_equity_status,
    get_equity_summary,
)
from app.geospatial.service import (
    accessibility_outputs_are_current,
    run_accessibility,
)
from app.ui.components import (
    render_brand_lockup,
    render_empty_state,
    render_page_heading,
    render_public_footer,
    render_public_header,
)
from app.ui.copy import (
    TAGLINE,
    WORKSPACE_NAVIGATION_GROUPS,
)
from app.ui.theme import apply_theme


def register_pages() -> None:
    """Register the public site, product workspace, and diagnostics page."""

    @ui.page("/")
    def landing_page() -> None:
        apply_theme()
        render_public_header()
        with ui.element("div").classes("landing-main"):
            with ui.element("section").classes("landing-hero"):
                with ui.element("div"):
                    ui.label(TAGLINE).classes("landing-tagline")
                    with ui.element("h1").classes("landing-title"):
                        ui.label("Healthcare accessibility.")
                    ui.label(
                        "A global platform for public agencies and health partners "
                        "planning access to care."
                    ).classes("landing-copy")
                    with ui.row().classes("public-actions landing-cta"):
                        ui.link("Open workspace", "/workspace").classes(
                            "action-link action-primary"
                        )
                        ui.link("Explore capabilities", "#capabilities").classes(
                            "action-link action-secondary"
                        )
                    ui.label("No validated study areas are available yet.").classes("landing-note")
                with (
                    ui.element("section")
                    .props('aria-label="International product design"')
                    .classes("scope-panel")
                ):
                    ui.label("GLOBAL BY DESIGN").classes("scope-heading")
                    ui.label(
                        "Study areas, data coverage, and planning assumptions are "
                        "configured independently for each geography."
                    ).classes("scope-copy")
                    ui.label(
                        "No country is treated as available until its data is validated."
                    ).classes("scope-copy")

            with ui.element("section").props('id="capabilities"').classes("capabilities-section"):
                with ui.element("div").classes("section-heading-row"):
                    with ui.element("h2").classes("section-heading"):
                        ui.label("Planned capabilities")
                    ui.label("Not available yet").classes("section-context")
                with ui.element("div").classes("capability-grid"):
                    for title, description in (
                        (
                            "Healthcare accessibility",
                            "Compare travel access using documented, configurable assumptions.",
                        ),
                        (
                            "Health equity context",
                            "Interpret sourced indicators with coverage and limitations.",
                        ),
                        (
                            "Resource planning",
                            "Compare mobile service options with human oversight.",
                        ),
                    ):
                        with ui.element("div").classes("capability-item"):
                            ui.label(title).classes("capability-title")
                            ui.label(description).classes("capability-copy")
        render_public_footer()

    @ui.page("/workspace")
    def workspace_page() -> None:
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

        with layout:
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
                        areas = list_study_areas()
                        if areas:
                            real_area = next(
                                (area for area in areas if area.study_area_id == "morocco-azilal"),
                                areas[0],
                            )
                            ui.button(
                                real_area.administrative_region or real_area.country_name,
                                icon="public",
                            ).props('disable flat aria-label="Study area selector"').classes(
                                "study-area-selector"
                            )
                        else:
                            ui.button("No area", icon="public").props(
                                'disable flat aria-label="Study area selector; no validated '
                                'study areas are available"'
                            ).classes("study-area-selector")

                with ui.element("main").classes("workspace-content"):
                    render_page_heading(
                        "Overview",
                        "A global workspace for healthcare access planning.",
                    )
                    if areas:
                        overview_real_area = next(
                            (area for area in areas if area.study_area_id == "morocco-azilal"),
                            None,
                        )
                        if overview_real_area:
                            with ui.element("section").classes("empty-state"):
                                ui.icon("public").classes("empty-state-icon")
                                ui.label(
                                    overview_real_area.administrative_region
                                    or overview_real_area.country_name
                                ).classes("empty-state-title")
                                ui.label(
                                    "Real boundary, population, facilities, "
                                    "and roads are available."
                                ).classes("empty-state-copy")
                        else:
                            render_empty_state(
                                "No validated study areas available.",
                                "No real study area is currently marked validated.",
                            )
                    else:
                        render_empty_state(
                            "No study areas available.",
                            "No validated study areas or datasets are connected.",
                        )

    @ui.page("/data")
    def data_explorer_page(study_area_id: str | None = None) -> None:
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
                        study_areas = list_study_areas()
                        study_area_options = {
                            item.study_area_id: item.study_area_id for item in study_areas
                        }
                        selected_study_area = (
                            study_area_id
                            if study_area_id in study_area_options
                            else (
                                "morocco-azilal"
                                if "morocco-azilal" in study_area_options
                                else (study_areas[0].study_area_id if study_areas else None)
                            )
                        )
                        ui.select(
                            study_area_options,
                            value=selected_study_area,
                            label="Study area",
                            on_change=lambda event: ui.navigate.to(
                                f"/data?study_area_id={event.value}"
                            ),
                        ).props("dense outlined").classes("data-study-selector")

                with ui.element("main").classes("workspace-content"):
                    render_page_heading(
                        "Data Explorer",
                        "Dataset catalog, provenance, and validation status.",
                    )
                    catalog = list_catalog(selected_study_area)
                    with ui.element("div").classes("data-toolbar"):
                        with ui.row().classes("data-toolbar-actions"):
                            ui.button(
                                "Run synthetic pipeline",
                                icon="play_arrow",
                                on_click=run_synthetic,
                            ).props("no-caps unelevated").classes("action-primary-button")

                            async def handle_upload(
                                event: UploadEventArguments,
                            ) -> None:
                                areas = list_study_areas()
                                if not areas:
                                    ui.notify(
                                        "Create or run a synthetic study area before importing.",
                                        type="warning",
                                    )
                                    return
                                study_area_id = areas[0].study_area_id
                                name = Path(event.file.name).name
                                suffix = Path(name).suffix.lower()
                                if suffix not in {".csv", ".geojson", ".json"}:
                                    ui.notify(
                                        "Supported imports: CSV or GeoJSON.",
                                        type="negative",
                                    )
                                    return
                                raw_directory = Path("data") / "raw" / study_area_id
                                raw_directory.mkdir(parents=True, exist_ok=True)
                                source_path = raw_directory / name
                                content = await event.file.read()
                                source_path.write_bytes(content)
                                destination = study_area_directory(study_area_id) / (
                                    "import.geojson" if suffix != ".csv" else "import.gpkg"
                                )
                                frame = import_local_geodata(
                                    source_path,
                                    destination,
                                    "other",
                                )
                                checksum = hashlib.sha256(destination.read_bytes()).hexdigest()
                                dataset_id = f"{study_area_id}-local-import"
                                save_catalog_records(
                                    [
                                        DatasetCatalogRecord(
                                            dataset_id=dataset_id,
                                            study_area_id=study_area_id,
                                            dataset_name=name,
                                            source_organization="Local import",
                                            source_url=None,
                                            license_status="Unknown",
                                            download_timestamp=None,
                                            file_checksum=f"sha256:{checksum}",
                                            data_format=suffix.removeprefix(".").upper(),
                                            crs=str(frame.crs) if frame.crs else None,
                                            record_count=len(frame),
                                            classification=DataClassification.REAL,
                                            availability_status=DatasetStatus.DOWNLOADED,
                                            validation_status=ValidationStatus.NOT_ASSESSED,
                                            known_limitations=(
                                                "Imported data has not been operationally "
                                                "validated.",
                                            ),
                                        )
                                    ]
                                )
                                ui.notify("Data imported; validation required.", type="warning")
                                ui.navigate.reload()

                            ui.upload(
                                label="Import data",
                                auto_upload=True,
                                on_upload=handle_upload,
                            ).props("accept=.csv,.geojson,.json").classes("data-upload")

                    catalog_rows = [
                        {
                            "Dataset": record.dataset_name,
                            "Study area": record.study_area_id,
                            "Source": record.source_organization,
                            "Classification": record.classification.value,
                            "Status": record.validation_status.value,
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
                                {"name": "Status", "label": "Status", "field": "Status"},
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
                                    readiness = report.get("readiness_status", "loaded")
                                    if record_count is None:
                                        ui.label(str(readiness)).classes("quality-copy")
                                    else:
                                        ui.label(
                                            f"Records: {record_count} · Readiness: {readiness}"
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

        study_areas = list_study_areas()
        selected_id = next(
            (area.study_area_id for area in study_areas if area.study_area_id == "morocco-azilal"),
            study_areas[0].study_area_id if study_areas else None,
        )

        with layout:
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
                    if selected_id:
                        ui.label(selected_id).classes("study-area-selector")

                with ui.element("main").classes("workspace-content accessibility-content"):
                    render_page_heading(
                        "Accessibility",
                        "Modeled travel access to mapped healthcare facilities.",
                    )
                    if selected_id:
                        threshold_select = ui.select(
                            options=[15, 30, 45, 60, 90, 120],
                            value=30,
                            label="Coverage threshold (minutes)",
                        ).props("dense outlined")
                        facility_filter = ui.select(
                            options={
                                "": "All mapped types",
                                "hospital": "Hospital",
                                "clinic": "Clinic",
                                "doctor": "Doctor",
                            },
                            value="",
                            label="Facility type",
                        ).props("dense outlined")

                        async def run_analysis() -> None:
                            directory = study_area_directory(selected_id)
                            threshold_tuple = tuple(
                                sorted(
                                    {
                                        int(threshold_select.value),
                                        15,
                                        30,
                                        45,
                                        60,
                                        90,
                                        120,
                                    }
                                )
                            )
                            try:
                                summary = await asyncio.to_thread(
                                    run_accessibility,
                                    selected_id,
                                    str(directory),
                                    threshold_tuple,
                                    (
                                        (str(facility_filter.value),)
                                        if facility_filter.value
                                        else ()
                                    ),
                                )
                                (directory / "accessibility-summary.json").write_text(
                                    json.dumps(summary, indent=2),
                                    encoding="utf-8",
                                )
                            except (OSError, ValueError, RuntimeError) as error:
                                ui.notify(
                                    f"Accessibility analysis failed: {error}",
                                    type="negative",
                                )
                                return
                            ui.navigate.reload()

                        ui.button(
                            "Run analysis",
                            icon="route",
                            on_click=run_analysis,
                        ).props("no-caps unelevated").classes("action-primary-button")
                    summary: dict[str, object] | None = None
                    summary_stale = False
                    if selected_id:
                        directory = study_area_directory(selected_id)
                        summary_path = directory / "accessibility-summary.json"
                        if summary_path.exists():
                            output_status = accessibility_outputs_are_current(directory)
                            summary_stale = output_status is False
                            if not summary_stale:
                                try:
                                    loaded_summary = json.loads(
                                        summary_path.read_text(encoding="utf-8")
                                    )
                                except (OSError, json.JSONDecodeError):
                                    loaded_summary = None
                                if isinstance(loaded_summary, dict):
                                    summary = loaded_summary

                    if summary:
                        coverage_rows = cast(
                            list[dict[str, object]],
                            summary["coverage"],
                        )
                        threshold_30 = next(
                            (row for row in coverage_rows if row["threshold_min"] == 30),
                            None,
                        )
                        mean_travel_label = "Unavailable"
                        if threshold_30 and threshold_30["weighted_mean_travel_time_s"] is not None:
                            mean_seconds = float(str(threshold_30["weighted_mean_travel_time_s"]))
                            mean_travel_label = f"{mean_seconds / 60:.1f} min"
                        with ui.element("div").classes("accessibility-kpis"):
                            for label, value in (
                                ("Total population", f"{summary['total_valid_population']:,.0f}"),
                                (
                                    "Mapped facilities",
                                    str(summary["selected_mapped_facility_count"]),
                                ),
                                (
                                    "30-minute coverage",
                                    (
                                        f"{threshold_30['coverage_percent']:.1f}%"
                                        if threshold_30
                                        else "Unavailable"
                                    ),
                                ),
                                (
                                    "Mean travel time",
                                    mean_travel_label,
                                ),
                            ):
                                with ui.element("div").classes("accessibility-kpi"):
                                    ui.label(label).classes("quality-copy")
                                    ui.label(value).classes("accessibility-kpi-value")

                        with ui.element("div").classes("accessibility-layout"):
                            if selected_id is None:
                                raise RuntimeError("Accessibility page has no selected study area")
                            boundary = gpd.read_file(
                                study_area_directory(selected_id) / "administrative.geojson"
                            ).to_crs("EPSG:4326")
                            center = boundary.geometry.union_all().centroid
                            map_widget = ui.leaflet(
                                center=(center.y, center.x),
                                zoom=8,
                            ).classes("accessibility-map")
                            map_widget.run_map_method(
                                "scrollWheelZoom.disable",
                            )
                            facilities = gpd.read_file(
                                study_area_directory(selected_id) / "facilities.geojson"
                            ).to_crs("EPSG:4326")
                            for _, row in facilities.head(100).iterrows():
                                point = row.geometry.centroid
                                map_widget.marker(
                                    latlng=(point.y, point.x),
                                )

                            with ui.element("section").classes("quality-panel"):
                                ui.label("Coverage thresholds").classes("quality-heading")
                                for row in coverage_rows:
                                    with ui.element("div").classes("quality-row"):
                                        ui.label(f"{row['threshold_min']} minutes").classes(
                                            "quality-dataset"
                                        )
                                        ui.label(f"{row['coverage_percent']:.1f}% covered").classes(
                                            "quality-copy"
                                        )
                    else:
                        render_empty_state(
                            (
                                "Stored accessibility analysis is out of date."
                                if summary_stale
                                else "No accessibility analysis available."
                            ),
                            (
                                "Run the analysis again to match the current input datasets."
                                if summary_stale
                                else "The selected study area does not have all required datasets."
                            ),
                        )

    @ui.page("/priority")
    def priority_page(
        study_area_id: str | None = None,
        threshold_minutes: int = 30,
    ) -> None:
        apply_theme()
        areas = list_study_areas()
        options = {area.study_area_id: area.study_area_id for area in areas}
        selected_id = (
            study_area_id
            if study_area_id in options
            else (areas[0].study_area_id if areas else None)
        )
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
                            ui.select(
                                {value: f"{value} minutes" for value in thresholds},
                                value=selected_threshold,
                                label="Modeled threshold",
                                on_change=lambda event: navigate_with_selection(
                                    str(selected_id),
                                    int(event.value),
                                ),
                            ).props("dense outlined").classes("priority-threshold")

                    if selected_id is None:
                        render_empty_state(
                            "No study areas available.",
                            "Configure a study area and validate its required datasets first.",
                        )
                    else:
                        readiness = get_equity_status(selected_id)
                        if readiness["status"] != "ready":
                            with ui.element("section").classes("priority-notice"):
                                ui.label(
                                    str(readiness.get("reason", "Results are unavailable."))
                                ).classes("priority-notice-copy")
                                if readiness.get("reason") == (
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
                                            },
                                            "grid": {
                                                "left": 44,
                                                "right": 20,
                                                "top": 40,
                                                "bottom": 36,
                                            },
                                            "xAxis": {
                                                "type": "category",
                                                "data": [str(row["threshold_min"]) for row in rows],
                                                "name": "Minutes",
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
                                out_of_area_population = quality.get(
                                    "out_of_area_population"
                                )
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
                                                    readiness.get(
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
        settings = get_settings()
        apply_theme()
        with ui.element("header").classes("diagnostics-header"):
            with ui.element("div").classes("diagnostics-header-inner"):
                render_brand_lockup()
                ui.link("Back to workspace", "/workspace").classes("text-link")
        with ui.element("main").classes("diagnostics-main"):
            render_page_heading(
                "Technical status",
                "Application diagnostics; no health datasets are connected.",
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
                    "GET /api/health confirms this process can respond.",
                    "Available",
                    "available",
                )
                _render_diagnostics_row(
                    "Runtime environment",
                    settings.app_environment,
                    "Configured",
                    "available",
                )
                _render_diagnostics_row(
                    "Validated study areas",
                    "None configured. No country or region is represented as operational.",
                    "None available",
                    "neutral",
                )
                _render_diagnostics_row(
                    "Data connections",
                    "No real or synthetic health, population, or geographic datasets are loaded.",
                    "None connected",
                    "neutral",
                )
                _render_diagnostics_row(
                    "Analysis and planning modules",
                    "Accessibility, prioritization, resource planning, and reporting.",
                    "Planned",
                    "planned",
                )
                _render_diagnostics_row(
                    "Authentication and clinical workflows",
                    "Not implemented; do not use this application for patient records.",
                    "Not implemented",
                    "neutral",
                )
            with ui.row().classes("diagnostics-actions"):
                ui.link("Check API liveness", "/api/health").classes("action-link action-secondary")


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
