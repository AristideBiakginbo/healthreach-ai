"""Landing and technical status pages."""

from nicegui import ui

from app.config import get_settings
from app.ui.components import (
    render_feature_card,
    render_footer,
    render_header,
    render_section_heading,
)
from app.ui.theme import apply_theme


def register_pages() -> None:
    """Register the public NiceGUI pages."""

    @ui.page("/")
    def landing_page() -> None:
        apply_theme()
        render_header("home")
        with ui.column().classes("page-shell"):
            with ui.element("main"):
                with ui.element("section").classes("hero-grid"):
                    with ui.column():
                        ui.label("COMMUNITY-CENTERED HEALTHCARE ACCESS").classes("eyebrow")
                        ui.label("Bring healthcare closer to everyone.").classes("hero-title")
                        ui.label(
                            "HealthReach AI is being built to help communities understand "
                            "where care is hardest to reach and plan how mobile services "
                            "could help."
                        ).classes("hero-copy")
                        with ui.row().classes("hero-actions"):
                            ui.link("View technical status", "/status").classes("button-primary")
                            ui.link("How it will work", "#approach").classes("button-secondary")
                        ui.label(
                            "Phase 1 foundation · No geographic analysis, deployment "
                            "recommendations, or health data processing is implemented yet."
                        ).classes("phase-note")
                    with ui.card().classes("planning-card"):
                        ui.label("A thoughtful path from need to care").classes(
                            "planning-card-title"
                        )
                        ui.label(
                            "Future planning capabilities are shown as a roadmap, not as "
                            "current product features."
                        ).classes("planning-card-copy")
                        for number, title, description in (
                            (
                                "01",
                                "Understand community context",
                                "Bring together clearly sourced, quality-checked data.",
                            ),
                            (
                                "02",
                                "Explore geographic access",
                                "Compare travel access with transparent assumptions.",
                            ),
                            (
                                "03",
                                "Plan mobile services",
                                "Support human review of practical deployment options.",
                            ),
                        ):
                            with ui.element("div").classes("step-row"):
                                ui.label(number).classes("step-number")
                                with ui.column().classes("gap-0"):
                                    ui.label(title).classes("step-title")
                                    ui.label(description).classes("step-copy")
                                ui.label("Planned").classes("status-pill")

                with ui.element("section").props("id=approach").classes("content-section"):
                    render_section_heading(
                        "A responsible foundation",
                        "Make access decisions easier to understand.",
                        "The platform is designed for public-health planners and community "
                        "partners. Future analysis will make its data sources, limitations, "
                        "and assumptions visible instead of presenting estimates as facts.",
                    )
                    with ui.element("div").classes("feature-grid"):
                        render_feature_card(
                            "map",
                            "Geographic accessibility",
                            "Explore where travel distance and service availability may "
                            "create barriers, using validated geographic data.",
                        )
                        render_feature_card(
                            "groups",
                            "Health equity context",
                            "Interpret access alongside responsibly sourced community "
                            "context and documented data limitations.",
                        )
                        render_feature_card(
                            "local_shipping",
                            "Mobile service planning",
                            "Compare potential service options with transparent objectives "
                            "and human oversight.",
                        )

                    with ui.element("div").classes("notice-panel"):
                        ui.icon("verified_user").classes("notice-icon")
                        with ui.column().classes("gap-0"):
                            ui.label("Decision support, not diagnosis").classes("notice-title")
                            ui.label(
                                "HealthReach AI is not a clinical system and does not "
                                "diagnose, recommend treatment, or replace local expertise. "
                                "No health outcome or impact claim is being made."
                            ).classes("notice-copy")
            render_footer()

    @ui.page("/status")
    def technical_status_page() -> None:
        settings = get_settings()
        apply_theme()
        render_header("status")
        with ui.column().classes("page-shell"):
            with ui.element("main"):
                render_section_heading(
                    "Technical status",
                    "A clear view of what exists today.",
                    "This page distinguishes the running Phase 1 foundation from "
                    "capabilities that remain planned.",
                )
                with ui.element("section").classes("status-banner"):
                    ui.label("Phase 1 · Application foundation").classes("status-banner-title")
                    ui.label(
                        "The web application and liveness route are registered. No "
                        "external datasets, clinical records, or health-service systems "
                        "are connected."
                    ).classes("status-banner-copy")

                ui.label("Available in this foundation").classes("section-title").style(
                    "font-size: 22px; margin: 30px 0 14px;"
                )
                with ui.element("div").classes("status-list"):
                    _render_status_card(
                        "NiceGUI web application",
                        "Responsive landing page and technical status page.",
                        "Available",
                    )
                    _render_status_card(
                        "FastAPI liveness endpoint",
                        "GET /api/health reports that this process can serve requests.",
                        "Available",
                    )
                    _render_status_card(
                        "Runtime configuration",
                        f"Environment: {settings.app_environment}. Values load from "
                        "environment variables or an uncommitted .env file.",
                        "Available",
                    )
                    _render_status_card(
                        "Connected data sources",
                        "No real or synthetic health or geographic datasets are "
                        "currently loaded.",
                        "None connected",
                    )

                ui.label("Planned, not yet implemented").classes("section-title").style(
                    "font-size: 22px; margin: 34px 0 14px;"
                )
                with ui.element("div").classes("status-list"):
                    _render_status_card(
                        "Data engineering and geospatial intelligence",
                        "Source ingestion, validation, geographic access analysis, "
                        "and accessibility measures.",
                        "Planned",
                    )
                    _render_status_card(
                        "Optimization, simulation, and AI planning",
                        "Mobile deployment scenarios with explicit constraints, "
                        "human review, and auditable assumptions.",
                        "Planned",
                    )
                    _render_status_card(
                        "Impact evaluation and reporting",
                        "Evaluation methods and reports grounded in observed, "
                        "appropriately sourced data.",
                        "Planned",
                    )
                    _render_status_card(
                        "Authentication and clinical workflows",
                        "Not implemented; this foundation is not intended for "
                        "patient records or clinical decision-making.",
                        "Not implemented",
                    )
                with ui.row().classes("hero-actions"):
                    ui.link("Check API liveness", "/api/health").classes("button-primary")
                    ui.link("Return to overview", "/").classes("button-secondary")
            render_footer()


def _render_status_card(title: str, description: str, state: str) -> None:
    with ui.card().classes("status-card"):
        ui.label(title).classes("status-card-title")
        ui.label(description).classes("status-card-copy")
        ui.label(state).classes("status-card-state")
