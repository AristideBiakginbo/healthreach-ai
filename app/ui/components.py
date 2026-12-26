"""Reusable NiceGUI components shared by public and workspace pages."""

from nicegui import ui

from app.ui.copy import BRAND_NAME, PRODUCT_NAME

# Geometric reach mark: a location pin merging with a pulse line. The mark is
# intentionally an original vector identity rather than a stock icon.
_BRAND_MARK = (
    '<svg viewBox="0 0 36 36" role="img" aria-label="HealthReach AI">'
    '<defs><linearGradient id="hrMarkGradient" x1="4" y1="4" x2="32" y2="32" '
    'gradientUnits="userSpaceOnUse"><stop stop-color="#27D3C2"/>'
    '<stop offset="1" stop-color="#0EA5B7"/></linearGradient></defs>'
    '<rect x="1" y="1" width="34" height="34" rx="10.5" fill="#0B2545"/>'
    '<path d="M18.2 6.8c-5 0-8.9 3.8-8.9 8.7 0 6.4 8.9 13.7 8.9 13.7s8.9-7.3 '
    '8.9-13.7c0-4.9-3.9-8.7-8.9-8.7Z" fill="url(#hrMarkGradient)"/>'
    '<circle cx="18.2" cy="15.4" r="4.1" fill="#F8FAFC"/>'
    '<path d="M16.2 15.4h4M18.2 13.4v4" stroke="#0B2545" stroke-width="1.6" '
    'stroke-linecap="round"/>'
    '<circle cx="29.3" cy="8.2" r="2.1" fill="#FBBF24"/>'
    "</svg>"
)


def render_brand_lockup() -> None:
    """Render the HealthReach AI vector mark and wordmark."""
    with ui.link(target="/").classes("brand-lockup"):
        ui.html(_BRAND_MARK, sanitize=False).classes("brand-mark-svg")
        with ui.element("span").classes("brand-wordmark"):
            ui.label(BRAND_NAME).classes("brand-name")
            ui.label("AI").classes("brand-ai")


def render_public_header() -> None:
    """Render concise public navigation without developer routes."""
    with ui.element("header").classes("public-header public-header-v2"):
        with ui.element("div").classes("public-header-inner"):
            render_brand_lockup()
            with ui.element("nav").props('aria-label="Main navigation"').classes("public-nav"):
                ui.link("Platform", "#platform").classes("public-nav-link")
                ui.link("Capabilities", "#capabilities").classes(
                    "public-nav-link public-secondary-link"
                )
                ui.link("How it works", "#how-it-works").classes(
                    "public-nav-link public-secondary-link"
                )
                ui.link("Trust", "#trust").classes("public-nav-link public-secondary-link")
                ui.link("Sign in", "/login").classes("public-nav-link")
                ui.link("Open workspace", "/workspace").classes("action-link action-primary")


def render_public_footer() -> None:
    """Render the minimal public footer and separate diagnostics link."""
    with ui.element("footer").classes("public-footer public-footer-v2"):
        with ui.element("div").classes("public-footer-inner"):
            with ui.element("div").classes("footer-brand-block"):
                render_brand_lockup()
                ui.label(
                    "Healthcare intelligence for more equitable health systems."
                ).classes("footer-tagline")
            with ui.element("nav").props('aria-label="Footer navigation"').classes("footer-links"):
                ui.link("Explore the Platform", "/workspace").classes("footer-link")
                ui.link("Sign in", "/login").classes("footer-link")
                ui.link("Technical status", "/status").classes("footer-link")
            ui.label(f"© 2026 {PRODUCT_NAME}").classes("footer-copyright")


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
