"""Public authentication and protected account pages."""

from __future__ import annotations

import json

from nicegui import ui

from app.auth.models import Principal, Role
from app.auth.store import list_organization_users
from app.ui.components import render_brand_lockup
from app.ui.shell import render_user_menu
from app.ui.theme import apply_theme

_ROLE_LABELS = {
    Role.PLATFORM_ADMIN: "Platform administrator",
    Role.ORGANIZATION_ADMIN: "Organization administrator",
    Role.HEALTH_ANALYST: "Health analyst",
    Role.VIEWER: "Viewer",
}

_SIGNAL_ART = (
    '<svg class="auth-signal-art" viewBox="0 0 480 190" role="img" '
    'aria-label="Abstract reach and connection illustration">'
    '<defs><linearGradient id="authLine" x1="0" y1="0" x2="1" y2="1">'
    '<stop stop-color="#5EEAD4"/><stop offset="1" stop-color="#38BDF8"/>'
    "</linearGradient></defs>"
    '<g fill="none" stroke="url(#authLine)" stroke-width="1.2" opacity="0.65">'
    '<path d="M12 146 C86 88 134 156 204 97 S326 52 468 68"/>'
    '<path d="M10 170 C96 132 148 184 234 128 S355 94 468 110" opacity="0.5"/>'
    '<path d="M54 28 C130 72 154 15 230 57 S350 123 438 22" opacity="0.35"/>'
    "</g>"
    '<g fill="#0B2545" stroke="#5EEAD4" stroke-width="1.5">'
    '<circle cx="69" cy="90" r="7"/><circle cx="146" cy="113" r="10"/>'
    '<circle cx="229" cy="79" r="7"/><circle cx="314" cy="76" r="13"/>'
    '<circle cx="393" cy="65" r="8"/>'
    "</g>"
    '<g fill="#5EEAD4"><circle cx="69" cy="90" r="2.6"/><circle cx="229" cy="79" r="2.6"/>'
    '<circle cx="393" cy="65" r="2.8"/></g>'
    '<circle cx="314" cy="76" r="26" fill="rgba(45,212,191,0.12)" '
    'stroke="rgba(94,234,212,0.3)" stroke-width="1"/>'
    '<g fill="rgba(148,197,217,0.2)">'
    '<circle cx="28" cy="30" r="1.5"/><circle cx="52" cy="24" r="1.5"/>'
    '<circle cx="444" cy="154" r="1.5"/><circle cx="418" cy="164" r="1.5"/>'
    '<circle cx="456" cy="136" r="1.5"/></g></svg>'
)


def _get_principal() -> Principal | None:
    principal = getattr(ui.context.client.request.state, "principal", None)
    return principal if isinstance(principal, Principal) else None


def _initials(display_name: str) -> str:
    words = [part for part in display_name.split() if part]
    return "".join(part[0].upper() for part in words[:2]) or "HR"


def _render_auth_visual(
    *,
    eyebrow: str,
    heading: str,
    copy: str,
) -> None:
    with ui.element("section").classes("auth-visual"):
        render_brand_lockup()
        with ui.element("div").classes("auth-visual-copy"):
            with ui.element("span").classes("eyebrow"):
                with ui.element("span").classes("eyebrow-dot"):
                    pass
                ui.label(eyebrow)
            with ui.element("h1"):
                ui.label(heading)
            ui.label(copy).classes("auth-visual-lede")
            ui.html(_SIGNAL_ART, sanitize=False)
        with ui.element("div").classes("auth-trust-row"):
            for icon, text in (
                ("verified_user", "Role-based access"),
                ("domain", "Organization isolation"),
                ("fact_check", "Audit-ready evidence"),
            ):
                with ui.element("span"):
                    ui.icon(icon).props("aria-hidden=true")
                    ui.label(text)


def _render_mobile_brand() -> None:
    with ui.element("div").classes("auth-mobile-brand"):
        render_brand_lockup()


def register_auth_pages() -> None:
    @ui.page("/login")
    def login_page() -> None:
        apply_theme()
        with ui.element("main").classes("auth-v2"):
            _render_auth_visual(
                eyebrow="Healthcare intelligence platform",
                heading="Clear evidence. Confident decisions.",
                copy=(
                    "Sign in to explore validated study areas, understand health priorities, "
                    "and ask questions grounded in your authorized data."
                ),
            )
            with ui.element("section").classes("auth-panel"):
                with ui.element("div").classes("auth-card-v2"):
                    _render_mobile_brand()
                    ui.label("Secure access").classes("auth-eyebrow")
                    ui.label("Sign in").classes("auth-title")
                    ui.label(
                        "Use an administrator-provisioned account. "
                        "Public registration is disabled."
                    ).classes("auth-copy")
                    email = (
                        ui.input("Email")
                        .props("outlined autocomplete=username type=email autofocus")
                        .classes("auth-field")
                    )
                    password = (
                        ui.input(
                            "Password",
                            password=True,
                            password_toggle_button=True,
                        )
                        .props("outlined autocomplete=current-password")
                        .classes("auth-field")
                    )
                    error_label = ui.label("").classes("auth-error")

                    async def submit() -> None:
                        error_label.set_text("")
                        login_button.disable()
                        login_button.props("loading")
                        payload = {
                            "email": str(email.value or "").strip(),
                            "password": str(password.value or ""),
                        }
                        script = (
                            "const response = await fetch('/api/auth/login', {"
                            "method:'POST', headers:{'Content-Type':'application/json'}, "
                            "body:JSON.stringify(" + json.dumps(payload) + ")});"
                            "const text = await response.text();"
                            "let body; try { body = JSON.parse(text); } catch { body = {}; }"
                            "return {status: response.status, body};"
                        )
                        try:
                            result = await ui.run_javascript(script, timeout=30)
                        finally:
                            login_button.enable()
                            login_button.props(remove="loading")
                        if isinstance(result, dict) and result.get("status") == 200:
                            ui.navigate.to("/workspace")
                        elif isinstance(result, dict):
                            body = result.get("body")
                            detail = body.get("detail") if isinstance(body, dict) else None
                            error_label.set_text(
                                str(detail or "Sign-in failed. Check your credentials.")
                            )
                        else:
                            error_label.set_text(
                                "Sign-in failed. Authentication is unavailable."
                            )

                    login_button = ui.button("Sign in", on_click=submit).props(
                        "color=primary unelevated no-caps"
                    ).classes("auth-submit")
                    password.on("keydown.enter", submit)
                    with ui.element("p").classes("auth-footer-note"):
                        ui.label("Accounts are managed by your organization. ")
                        ui.link("Return to the public overview", "/")
                    ui.label(
                        "Protected by server-side sessions, Argon2id password hashing, and "
                        "role-aware authorization."
                    ).classes("auth-security-note")

    @ui.page("/access-denied")
    def access_denied_page() -> None:
        apply_theme()
        with ui.element("main").classes("auth-v2"):
            _render_auth_visual(
                eyebrow="Permission boundary",
                heading="Access follows your role and organization.",
                copy=(
                    "HealthReach AI protects study areas, data, and agent tools with explicit "
                    "authorization. This resource is outside your current access scope."
                ),
            )
            with ui.element("section").classes("auth-panel"):
                with ui.element("div").classes("auth-card-v2"):
                    _render_mobile_brand()
                    ui.icon("lock").classes("auth-state-icon").props("aria-hidden=true")
                    ui.label("Access denied").classes("auth-title")
                    ui.label(
                        "Your account does not have permission for this resource."
                    ).classes("auth-copy")
                    ui.link("Return to workspace", "/workspace").classes(
                        "action-link action-primary auth-state-action"
                    )
                    ui.link("Back to public overview", "/").classes("auth-back-link")

    @ui.page("/session-expired")
    def session_expired_page() -> None:
        apply_theme()
        with ui.element("main").classes("auth-v2"):
            _render_auth_visual(
                eyebrow="Session security",
                heading="Your work is protected.",
                copy=(
                    "Sessions expire after inactivity or at their configured lifetime. "
                    "Sign in again to continue with your authorized study-area context."
                ),
            )
            with ui.element("section").classes("auth-panel"):
                with ui.element("div").classes("auth-card-v2"):
                    _render_mobile_brand()
                    ui.icon("schedule").classes("auth-state-icon").props("aria-hidden=true")
                    ui.label("Session expired").classes("auth-title")
                    ui.label("Sign in again to continue.").classes("auth-copy")
                    ui.link("Sign in", "/login").classes(
                        "action-link action-primary auth-state-action"
                    )
                    ui.link("Back to public overview", "/").classes("auth-back-link")

    @ui.page("/profile")
    def profile_page() -> None:
        apply_theme()
        principal = _get_principal()
        if principal is None:
            ui.navigate.to("/login")
            return
        role_label = _ROLE_LABELS.get(principal.role, principal.role.value)
        with ui.element("main").classes("auth-admin-layout"):
            with ui.element("header").classes("auth-admin-topbar"):
                render_brand_lockup()
                render_user_menu(principal)
            with ui.element("div").classes("auth-admin-main"):
                with ui.element("section").classes("auth-card-v2"):
                    with ui.link(target="/map").classes("auth-admin-back"):
                        ui.icon("arrow_back").props("aria-hidden=true")
                        ui.label("Back to workspace")
                    ui.label("Account").classes("auth-eyebrow")
                    with ui.element("h1").classes("auth-title"):
                        ui.label("Profile & security")
                    ui.label(
                        "Your account identity, role, and organization scope are shown below."
                    ).classes("auth-copy")
                    with ui.element("div").classes("auth-account-summary"):
                        with ui.element("span").classes("auth-account-avatar"):
                            ui.label(_initials(principal.display_name))
                        with ui.element("div"):
                            ui.label(principal.display_name).classes("auth-account-name")
                            ui.label(principal.email).classes("auth-account-email")
                    with ui.element("dl").classes("auth-account-meta"):
                        for term, value in (
                            ("Display name", principal.display_name),
                            ("Email", principal.email),
                            ("Role", role_label),
                            ("Organization", principal.organization_name),
                            ("Account status", "Active · session authenticated"),
                        ):
                            with ui.element("div"):
                                with ui.element("dt"):
                                    ui.label(term)
                                with ui.element("dd"):
                                    ui.label(value)
                with ui.element("section").classes("auth-card-v2"):
                    ui.label("Security").classes("auth-eyebrow")
                    ui.label("Change password").classes("auth-title")
                    ui.label(
                        "Choose a new password with at least 12 characters. Your identity and "
                        "permissions stay unchanged."
                    ).classes("auth-copy")
                    new_password = (
                        ui.input(
                            "New password",
                            password=True,
                            password_toggle_button=True,
                        )
                        .props("outlined autocomplete=new-password")
                        .classes("auth-field")
                    )
                    password_status = ui.label("").classes("auth-error")

                    async def change_password() -> None:
                        password_status.set_text("")
                        csrf_token = await ui.run_javascript(
                            "document.cookie.split('; ').find(row => row.startsWith("
                            "'healthreach_csrf='))?.split('=')[1] || ''"
                        )
                        payload = {"password": str(new_password.value or "")}
                        script = (
                            "const response = await fetch('/api/auth/change-password', {"
                            "method:'POST', headers:{"
                            "'Content-Type':'application/json',"
                            "'X-CSRF-Token': " + json.dumps(str(csrf_token)) + "},"
                            "body:JSON.stringify(" + json.dumps(payload) + ")});"
                            "const text = await response.text();"
                            "let body; try { body = JSON.parse(text); } catch { body = {}; }"
                            "return {status: response.status, body};"
                        )
                        result = await ui.run_javascript(script, timeout=30)
                        if isinstance(result, dict) and result.get("status") == 200:
                            password_status.classes(
                                remove="auth-error", add="auth-status-positive"
                            )
                            password_status.set_text("Password changed.")
                            new_password.set_value("")
                        elif isinstance(result, dict):
                            body = result.get("body")
                            detail = body.get("detail") if isinstance(body, dict) else None
                            password_status.set_text(str(detail or "Password change failed."))

                    ui.button("Change password", on_click=change_password).props(
                        "outline no-caps"
                    ).classes("auth-submit auth-secondary-btn")

                    async def logout() -> None:
                        csrf_token = await ui.run_javascript(
                            "document.cookie.split('; ').find(row => row.startsWith("
                            "'healthreach_csrf='))?.split('=')[1] || ''"
                        )
                        script = (
                            "fetch('/api/auth/logout', {"
                            "method:'POST', headers:{"
                            "'X-CSRF-Token': " + json.dumps(str(csrf_token)) + ","
                            "'Content-Type':'application/json'},"
                            "body:'{}'}).then(() => { window.location='/login'; });"
                        )
                        await ui.run_javascript(script, timeout=30)

                    with ui.element("div").classes("auth-signout-zone"):
                        ui.label(
                            "Finished on a shared device? End your server-side session."
                        ).classes("auth-signout-copy")
                        ui.button("Sign out", icon="logout", on_click=logout).props(
                            "unelevated no-caps"
                        ).classes("auth-submit auth-signout-btn")

    @ui.page("/admin/users")
    def user_management_page() -> None:
        apply_theme()
        principal = _get_principal()
        if principal is None:
            ui.navigate.to("/login")
            return
        if principal.role not in (Role.PLATFORM_ADMIN, Role.ORGANIZATION_ADMIN):
            ui.navigate.to("/access-denied")
            return
        with ui.element("main").classes("auth-admin-layout"):
            with ui.element("header").classes("auth-admin-topbar"):
                render_brand_lockup()
                render_user_menu(principal)
            with ui.element("div").classes("auth-admin-main"):
                with ui.element("section").classes("auth-card-v2"):
                    with ui.link(target="/map").classes("auth-admin-back"):
                        ui.icon("arrow_back").props("aria-hidden=true")
                        ui.label("Back to workspace")
                    ui.label("Administration").classes("auth-eyebrow")
                    with ui.element("h1").classes("auth-title"):
                        ui.label("User management")
                    ui.label(
                        "Provision organization accounts. Public registration stays disabled, "
                        "and new users receive a temporary password."
                    ).classes("auth-copy")
                    email = (
                        ui.input("Email")
                        .props("outlined autocomplete=username type=email")
                        .classes("auth-field")
                    )
                    display_name = ui.input("Display name").props("outlined").classes(
                        "auth-field"
                    )
                    password = (
                        ui.input(
                            "Temporary password",
                            password=True,
                            password_toggle_button=True,
                        )
                        .props("outlined autocomplete=new-password")
                        .classes("auth-field")
                    )
                    role = (
                        ui.select(
                            options={
                                Role.ORGANIZATION_ADMIN.value: "Organization Administrator",
                                Role.HEALTH_ANALYST.value: "Health Analyst",
                                Role.VIEWER.value: "Viewer",
                            },
                            value=Role.HEALTH_ANALYST.value,
                            label="Role",
                        )
                        .props("outlined")
                        .classes("auth-field")
                    )
                    status = ui.label("").classes("auth-error")

                    @ui.refreshable
                    def render_users() -> None:
                        try:
                            users = list_organization_users(principal)
                        except PermissionError:
                            ui.label("User list unavailable for this role.").classes(
                                "auth-copy"
                            )
                            return
                        if not users:
                            ui.label("No users are provisioned in this organization.").classes(
                                "auth-copy"
                            )
                            return
                        with ui.element("div").classes("auth-user-list"):
                            for user in users:
                                with ui.element("div").classes("auth-user-row"):
                                    with ui.element("div"):
                                        ui.label(user.display_name).classes("auth-user-name")
                                        ui.label(user.email).classes("auth-user-email")
                                    ui.label(
                                        _ROLE_LABELS.get(user.role, user.role.value)
                                    ).classes("auth-user-role")

                    async def create_user() -> None:
                        status.classes(remove="auth-status-positive", add="auth-error")
                        csrf_token = await ui.run_javascript(
                            "document.cookie.split('; ').find(row => row.startsWith("
                            "'healthreach_csrf='))?.split('=')[1] || ''"
                        )
                        payload = {
                            "email": str(email.value or "").strip(),
                            "display_name": str(display_name.value or "").strip(),
                            "password": str(password.value or ""),
                            "role": str(role.value or Role.HEALTH_ANALYST.value),
                        }
                        script = (
                            "const response = await fetch('/api/auth/users', {"
                            "method:'POST', headers:{"
                            "'Content-Type':'application/json',"
                            "'X-CSRF-Token': " + json.dumps(str(csrf_token)) + "},"
                            "body:JSON.stringify(" + json.dumps(payload) + ")});"
                            "const text = await response.text();"
                            "let body; try { body = JSON.parse(text); } catch { body = {}; }"
                            "return {status: response.status, body};"
                        )
                        result = await ui.run_javascript(script, timeout=30)
                        if isinstance(result, dict) and result.get("status") == 200:
                            status.classes(remove="auth-error", add="auth-status-positive")
                            status.set_text("User provisioned.")
                            email.set_value("")
                            display_name.set_value("")
                            password.set_value("")
                            render_users.refresh()
                        elif isinstance(result, dict):
                            body = result.get("body")
                            detail = body.get("detail") if isinstance(body, dict) else None
                            status.set_text(str(detail or "User provisioning failed."))

                    ui.button("Provision user", on_click=create_user).props(
                        "color=primary unelevated no-caps"
                    ).classes("auth-submit")
                with ui.element("section").classes("auth-card-v2"):
                    ui.label("Organization access").classes("auth-eyebrow")
                    ui.label("Current users").classes("auth-title")
                    ui.label(
                        "Accounts visible to your administrator role within this organization."
                    ).classes("auth-copy")
                    render_users()
