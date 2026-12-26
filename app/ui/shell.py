"""Shared map-first application chrome and account controls."""

from __future__ import annotations

from collections.abc import Callable
from html import escape
from urllib.parse import urlencode

from nicegui import ui

from app.auth.models import Principal, Role
from app.ui.components import render_brand_lockup

_ROLE_LABELS = {
    Role.PLATFORM_ADMIN: "Platform administrator",
    Role.ORGANIZATION_ADMIN: "Organization administrator",
    Role.HEALTH_ANALYST: "Health analyst",
    Role.VIEWER: "Viewer",
}


def _icon(name: str) -> str:
    return f'<span class="material-icons hr-icon" aria-hidden="true">{escape(name)}</span>'


def render_global_search() -> None:
    """Render the functional client-side global search combobox."""
    markup = (
        '<div class="global-search" role="search">'
        + _icon("search")
        + '<input id="hr-global-search" type="search" autocomplete="off" '
        'spellcheck="false" placeholder="Search places, facilities, indicators…" '
        'aria-label="Search HealthReach" role="combobox" aria-autocomplete="list" '
        'aria-controls="hr-search-results" aria-expanded="false">'
        '<kbd class="search-shortcut" aria-hidden="true">Ctrl K</kbd>'
        '<div id="hr-search-results" class="search-results" role="listbox" '
        'aria-label="Search suggestions" hidden></div>'
        "</div>"
    )
    ui.html(markup, sanitize=False).classes("global-search-host")


def render_user_menu(principal: Principal | None) -> None:
    """Render an authorization-aware account menu with real actions only."""
    if principal is None:
        ui.link("Sign in", "/login").classes("topbar-signin")
        return
    words = [part for part in principal.display_name.split() if part]
    initials = "".join(part[0].upper() for part in words[:2]) or "HR"
    role_label = _ROLE_LABELS.get(principal.role, str(principal.role.value))
    admin_links = ""
    if principal.role in (Role.PLATFORM_ADMIN, Role.ORGANIZATION_ADMIN):
        admin_links += (
            '<a class="account-link" href="/admin/users">'
            + _icon("manage_accounts")
            + "User management</a>"
        )
    if principal.role == Role.PLATFORM_ADMIN:
        admin_links += (
            '<a class="account-link" href="/status">'
            + _icon("monitor_heart")
            + "Platform diagnostics</a>"
        )
    markup = (
        '<details class="account-menu">'
        f'<summary class="account-trigger" aria-label="Account menu for '
        f'{escape(principal.display_name)}">'
        f'<span class="account-avatar" aria-hidden="true">{escape(initials)}</span>'
        + _icon("expand_more")
        + "</summary>"
        '<div class="account-popover">'
        '<div class="account-identity">'
        '<span class="account-avatar account-avatar-large" aria-hidden="true">'
        f"{escape(initials)}</span>"
        "<div><strong>" + escape(principal.display_name) + "</strong>"
        f'<span>{escape(principal.email)}</span>'
        f'<small>{escape(role_label)} · {escape(principal.organization_name)}</small>'
        "</div></div>"
        '<div class="account-divider"></div>'
        '<a class="account-link" href="/profile">' + _icon("badge") + "Profile & security</a>"
        + admin_links
        + '<div class="account-divider"></div>'
        '<button type="button" class="account-link account-signout" data-hr-logout>'
        + _icon("logout")
        + "Sign out</button>"
        "</div></details>"
    )
    ui.html(markup, sanitize=False).classes("account-menu-host")


def render_map_rail(study_area_id: str | None) -> None:
    """Render the compact primary navigation used by the map workspace."""
    explore_url = "/map"
    assistant_url = "/assistant"
    planning_url = "/resource-planning"
    if study_area_id:
        explore_url += "?" + urlencode({"study_area_id": study_area_id})
        assistant_url += "?" + urlencode({"study_area_id": study_area_id})
        planning_url += "?" + urlencode({"study_area_id": study_area_id})
    markup = (
        '<nav class="app-rail" aria-label="Primary navigation">'
        f'<a class="rail-item rail-active" href="{escape(explore_url)}" aria-current="page" '
        'title="Explore the map">'
        + _icon("explore")
        + '<span class="rail-label">Explore</span></a>'
        '<button type="button" class="rail-item" data-hr-panel="layers" '
        'aria-controls="layer-drawer" aria-expanded="true" title="Map layers">'
        + _icon("layers")
        + '<span class="rail-label">Layers</span></button>'
        '<button type="button" class="rail-item" data-hr-panel="intelligence" '
        'aria-controls="context-panel" aria-expanded="false" title="Health intelligence">'
        + _icon("insights")
        + '<span class="rail-label">Intelligence</span></button>'
        f'<a class="rail-item" href="{escape(assistant_url)}" title="AI Assistant">'
        + _icon("auto_awesome")
        + '<span class="rail-label">Ask AI</span></a>'
        f'<a class="rail-item" href="{escape(planning_url)}" title="Resource Planning">'
        + _icon("inventory_2")
        + '<span class="rail-label">Planning</span></a>'
        "</nav>"
    )
    ui.html(markup, sanitize=False).classes("app-rail-host")


def render_map_controls() -> None:
    """Render floating map controls backed by real Leaflet and browser APIs."""
    controls: tuple[tuple[str, str, str, str], ...] = (
        ("zoom-in", "add", "Zoom in", "false"),
        ("zoom-out", "remove", "Zoom out", "false"),
        ("reset", "restart_alt", "Reset map view", "false"),
        ("locate", "my_location", "Fit study area to view", "false"),
        ("legend", "legend_toggle", "Show map legend", "true"),
        ("fullscreen", "fullscreen", "Toggle fullscreen", "false"),
    )
    parts = ['<div class="map-controls" role="group" aria-label="Map controls">']
    for action, icon_name, label, expanded in controls:
        parts.append(
            f'<button type="button" class="map-control" data-map-action="{action}" '
            f'aria-label="{label}" title="{label}"'
            + (
                f' aria-expanded="{expanded}" aria-controls="map-legend"'
                if expanded != "false"
                else ""
            )
            + ">"
            + _icon(icon_name)
            + "</button>"
        )
    parts.append("</div>")
    ui.html("".join(parts), sanitize=False).classes("map-controls-host")


def render_app_navigation(toggle_navigation: Callable[[], None]) -> None:
    """Render the compact shared navigation for secondary workspaces.

    Primary destinations map directly to the four product areas. Deeper
    analytical screens remain available under a clearly secondary tools group.
    """
    request = ui.context.client.request
    path = str(request.url.path)
    study_area_id = request.query_params.get("study_area_id")
    principal_raw = getattr(request.state, "principal", None)
    principal = principal_raw if isinstance(principal_raw, Principal) else None

    def with_area(target: str, keys: tuple[str, ...] = ("study_area_id",)) -> str:
        params = {key: request.query_params[key] for key in keys if request.query_params.get(key)}
        return f"{target}?{urlencode(params)}" if params else target

    primary = [
        ("Explore", "explore", with_area("/map"), path == "/map"),
        (
            "Health Intelligence",
            "insights",
            with_area("/health-priority"),
            path == "/health-priority",
        ),
        ("AI Assistant", "auto_awesome", with_area("/assistant"), path == "/assistant"),
        (
            "Resource Planning",
            "inventory_2",
            with_area("/resource-planning"),
            path == "/resource-planning",
        ),
    ]
    tools = [
        ("Health burden", "monitor_heart", with_area("/health-burden"), path == "/health-burden"),
        ("Accessibility results", "route", "/accessibility", path == "/accessibility"),
        (
            "Population priority screen",
            "location_searching",
            with_area("/priority", ("study_area_id", "threshold_minutes")),
            path == "/priority",
        ),
        ("Data & sources", "storage", with_area("/data"), path == "/data"),
    ]
    account = [("Profile & security", "badge", "/profile", path == "/profile")]
    if principal is not None and principal.role in (
        Role.PLATFORM_ADMIN,
        Role.ORGANIZATION_ADMIN,
    ):
        account.append(
            ("User management", "manage_accounts", "/admin/users", path == "/admin/users")
        )
    if principal is not None and principal.role == Role.PLATFORM_ADMIN:
        account.append(("Platform diagnostics", "monitor_heart", "/status", path == "/status"))
    sections = [
        ("PRIMARY", primary),
        ("ANALYSIS TOOLS", tools),
        ("ACCOUNT" if principal is not None else "PUBLIC", account),
    ]
    with (
        ui.element("aside")
        .props('id="workspace-sidebar" aria-label="Workspace navigation"')
        .classes("workspace-sidebar sidebar-v2")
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
            for heading, items in sections:
                if not items:
                    continue
                with ui.element("div").classes("workspace-nav-group"):
                    with ui.element("div").classes("workspace-nav-heading"):
                        ui.label(heading)
                    for label, icon, href, active in items:
                        link_classes = "workspace-nav-link" + (
                            " workspace-nav-link-active" if active else ""
                        )
                        link = ui.link(target=href).classes(link_classes)
                        if active:
                            link.props('aria-current="page"')
                        with link:
                            ui.icon(icon).classes("workspace-nav-icon").props("aria-hidden=true")
                            ui.label(label).classes("workspace-nav-label")
            if study_area_id:
                ui.html(
                    '<div class="sidebar-context-note"><span>Active study area</span>'
                    f"<strong>{escape(study_area_id)}</strong></div>",
                    sanitize=False,
                )
    ui.element("div").props('aria-hidden="true"').classes("sidebar-scrim").on(
        "click", lambda _: toggle_navigation()
    )
