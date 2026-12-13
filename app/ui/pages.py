"""Public, workspace, and diagnostics pages."""

from nicegui import ui

from app.config import get_settings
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
                    ui.label("No validated study areas are available yet.").classes(
                        "landing-note"
                    )
                with ui.element("section").props(
                    'aria-label="International product design"'
                ).classes("scope-panel"):
                    ui.label("GLOBAL BY DESIGN").classes("scope-heading")
                    ui.label(
                        "Study areas, data coverage, and planning assumptions are "
                        "configured independently for each geography."
                    ).classes("scope-copy")
                    ui.label(
                        "No country is treated as available until its data is validated."
                    ).classes("scope-copy")

            with ui.element("section").props('id="capabilities"').classes(
                "capabilities-section"
            ):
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
            with ui.element("aside").props(
                'id="workspace-sidebar" aria-label="Workspace navigation"'
            ).classes("workspace-sidebar"):
                with ui.element("div").classes("workspace-sidebar-brand"):
                    render_brand_lockup()
                    ui.button(
                        "Close",
                        icon="close",
                        on_click=toggle_navigation,
                    ).props('aria-label="Close navigation" flat').classes(
                        "sidebar-close-button"
                    )
                with ui.element("nav").props(
                    'aria-label="Product sections"'
                ).classes("workspace-sidebar-content"):
                    for group_name, items in WORKSPACE_NAVIGATION_GROUPS:
                        with ui.element("div").classes("workspace-nav-group"):
                            if group_name:
                                ui.label(group_name).classes("workspace-nav-heading")
                            for label, icon, is_active in items:
                                if is_active:
                                    with ui.link(target="/workspace").props(
                                        'aria-label="Overview" aria-current="page"'
                                    ).classes(
                                        "workspace-nav-link workspace-nav-link-active"
                                    ):
                                        ui.icon(icon).classes(
                                            "workspace-nav-icon"
                                        ).props("aria-hidden=true")
                                        ui.label(label).classes("workspace-nav-label")
                                else:
                                    with ui.element("div").props(
                                        f'role="link" aria-disabled="true" '
                                        f'aria-label="{label}, planned"'
                                    ).classes("workspace-nav-disabled"):
                                        ui.icon(icon).classes(
                                            "workspace-nav-icon"
                                        ).props("aria-hidden=true")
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
                        with ui.element("nav").props(
                            'aria-label="Breadcrumb"'
                        ).classes("breadcrumbs"):
                            ui.label("Workspace")
                            ui.icon("chevron_right").props("aria-hidden=true")
                            ui.label("Overview").classes("breadcrumb-current")
                    with ui.element("div").classes("workspace-topbar-end"):
                        ui.button("No area", icon="public").props(
                            'disable flat aria-label="Study area selector; no validated '
                            'study areas are available"'
                        ).classes("study-area-selector").style(
                            "color: #64748B !important;"
                        )

                with ui.element("main").classes("workspace-content"):
                    render_page_heading(
                        "Overview",
                        "A global workspace for healthcare access planning.",
                    )
                    render_empty_state(
                        "No study areas available.",
                        "No validated study areas or datasets are connected.",
                    )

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
                ui.link("Check API liveness", "/api/health").classes(
                    "action-link action-secondary"
                )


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
