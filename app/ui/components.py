"""Reusable NiceGUI components shared by application pages."""

from nicegui import ui


def render_header(active_page: str) -> None:
    """Render the shared site header and navigation."""
    with ui.element("header").classes("site-header"):
        with ui.element("div").classes("header-inner"):
            with ui.row().classes("brand-lockup items-center no-wrap"):
                ui.icon("health_and_safety").classes("brand-mark")
                ui.label("HealthReach AI").classes("brand-name")
            with ui.row().classes("site-nav items-center no-wrap"):
                for label, target, page in (
                    ("Overview", "/", "home"),
                    ("Technical status", "/status", "status"),
                ):
                    link = ui.link(label, target).classes("nav-link")
                    if active_page == page:
                        link.classes(add="nav-link-active")


def render_footer() -> None:
    """Render the shared footer and decision-support disclaimer."""
    with ui.element("footer").classes("footer-inner"):
        ui.label("HealthReach AI · Bring healthcare closer to everyone.")
        ui.label("Decision support only · Not for diagnosis or treatment.")


def render_section_heading(eyebrow: str, title: str, description: str) -> None:
    """Render a consistent section heading."""
    with ui.column().classes("section-heading"):
        ui.label(eyebrow).classes("eyebrow")
        ui.label(title).classes("section-title")
        ui.label(description).classes("section-copy")


def render_feature_card(icon: str, title: str, description: str) -> None:
    """Render a roadmap card without implying that the feature is implemented."""
    with ui.card().classes("feature-card"):
        ui.icon(icon).classes("feature-icon")
        ui.label(title).classes("feature-title")
        ui.label(description).classes("feature-copy")
        ui.label("Planned").classes("status-card-state")
