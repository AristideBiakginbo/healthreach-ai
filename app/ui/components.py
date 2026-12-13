"""Reusable NiceGUI components shared by public and workspace pages."""

from nicegui import ui

from app.ui.copy import BRAND_NAME, PRODUCT_NAME


def render_brand_lockup() -> None:
    """Render the product-facing brand."""
    with ui.link(target="/").classes("brand-lockup"):
        ui.icon("health_and_safety").classes("brand-mark").props("aria-hidden=true")
        ui.label(BRAND_NAME).classes("brand-name")


def render_public_header() -> None:
    """Render concise public navigation without developer routes."""
    with ui.element("header").classes("public-header"):
        with ui.element("div").classes("public-header-inner"):
            render_brand_lockup()
            with ui.element("nav").props('aria-label="Main navigation"').classes("public-nav"):
                ui.link("Capabilities", "#capabilities").classes(
                    "public-nav-link public-secondary-link"
                )
                ui.link("Open workspace", "/workspace").classes("action-link action-primary")


def render_public_footer() -> None:
    """Render the minimal public footer and separate diagnostics link."""
    with ui.element("footer").classes("public-footer"):
        with ui.element("div").classes("public-footer-inner"):
            ui.label(PRODUCT_NAME)
            ui.link("Technical status", "/status").classes("text-link")


def render_page_heading(title: str, description: str) -> None:
    """Render a semantic workspace page heading."""
    with ui.element("header").classes("page-heading"):
        with ui.element("h1").classes("page-title"):
            ui.label(title)
        ui.label(description).classes("page-description")


def render_empty_state(title: str, description: str) -> None:
    """Render an accessible empty state when product data is unavailable."""
    with ui.element("section").props('aria-labelledby="empty-state-title"').classes(
        "empty-state"
    ):
        ui.icon("public").classes("empty-state-icon").props("aria-hidden=true")
        with ui.element("h2").props('id="empty-state-title"').classes("empty-state-title"):
            ui.label(title)
        ui.label(description).classes("empty-state-copy")
