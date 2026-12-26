"""NiceGUI AI Healthcare Intelligence Assistant workspace (/assistant)."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable

from nicegui import ui

from app.agent.llm_adapter import llm_is_configured
from app.agent.orchestrator import run_agent_turn
from app.agent.schemas import AgentChatRequest, AgentChatResponse, AgentOperatingMode
from app.auth.models import Principal
from app.auth.store import create_agent_session, reset_agent_session
from app.config import get_settings
from app.data_engineering.catalog import list_catalog, list_study_areas
from app.domain.study_area import StudyArea
from app.ui.components import render_page_heading
from app.ui.shell import render_app_navigation
from app.ui.study_area_selection import select_default_study_area
from app.ui.theme import apply_theme

logger = logging.getLogger(__name__)


def _example_questions(area: StudyArea | None) -> tuple[str, ...]:
    if area is None:
        territory = "this study area"
    else:
        territory = (
            area.administrative_region
            or area.country_name
            or "this study area"
        )
    return (
        f"Which territories in {territory} should be investigated as healthcare priorities?",
        f"What health indicators are available for {territory}?",
        f"What are the main reported health burdens in {territory}?",
        "What health information is available at the regional level?",
        f"Which health indicators have missing local data for {territory}?",
        "What are the main healthcare accessibility gaps?",
        "What would change if I used a different priority weighting scenario?",
        f"What planning solutions are persisted for {territory}?",
        "What are the main limitations of this assessment?",
    )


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
    return selected or min(
        areas,
        key=lambda area: (area.study_area_id.casefold(), area.study_area_id),
    )


def register_assistant_page() -> None:
    """Register the /assistant NiceGUI conversational workspace."""

    @ui.page("/assistant")
    def assistant_page(study_area_id: str | None = None) -> None:
        principal = getattr(ui.context.client.request.state, "principal", None)
        if not isinstance(principal, Principal):
            ui.navigate.to("/login")
            return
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
            areas = tuple(list_study_areas())
        except Exception:
            logger.exception("Could not list study areas for /assistant")
            areas = ()

        selected_area = _select_study_area(areas, study_area_id)
        session_id = create_agent_session(principal)
        llm_ready = llm_is_configured()
        history: list[tuple[str, str, AgentChatResponse | None]] = []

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
                            ui.label("AI Assistant").classes("breadcrumb-current")
                    with ui.element("div").classes("workspace-topbar-end"):
                        ui.label(
                            "LLM-assisted mode" if llm_ready else "Deterministic mode"
                        ).classes(
                            "hmap-badge " + ("hb-badge-info" if llm_ready else "hmap-badge-ok")
                        )
                        if areas and selected_area is not None:
                            area_options = {
                                area.study_area_id: (
                                    f"{area.administrative_region or area.country_name} "
                                    f"({area.study_area_id})"
                                )
                                for area in areas
                            }
                            area_select = ui.select(
                                options=area_options,
                                value=selected_area.study_area_id,
                                label="Study area",
                            ).props('dense outlined aria-label="Select study area"').classes(
                                "hmap-area-select"
                            )
                        else:
                            area_select = None

                with ui.element("main").classes("workspace-content hmap-content"):
                    render_page_heading(
                        "AI Healthcare Intelligence Assistant",
                        "Evidence-grounded answers from deterministic HealthReach tools and "
                        "persisted snapshots.",
                    )

                    with ui.element("div").classes("hmap-workspace"):
                        with ui.element("aside").classes("hmap-sidebar"):
                            with ui.element("section").classes("hmap-panel"):
                                with ui.element("h2").classes("hmap-panel-heading"):
                                    ui.label("Example questions")
                                questions = _example_questions(selected_area)
                                for q in questions[:4]:
                                    ui.button(
                                        q,
                                        on_click=lambda _e, question=q: asyncio.create_task(
                                            submit_question(question)
                                        ),
                                    ).props("flat no-caps align=left").classes("hb-example-btn")
                                if len(questions) > 4:
                                    with ui.expansion(
                                        f"More suggested questions ({len(questions) - 4})"
                                    ).props("dense").classes(
                                        "w-full hr-secondary-disclosure assistant-more-prompts"
                                    ):
                                        for q in questions[4:]:
                                            ui.button(
                                                q,
                                                on_click=lambda _e, question=q: asyncio.create_task(
                                                    submit_question(question)
                                                ),
                                            ).props("flat no-caps align=left").classes(
                                                "hb-example-btn"
                                            )

                        with ui.element("section").classes("hmap-map-column"):
                            chat_panel = ui.element("div").classes("hmap-panel hb-chat-panel")
                            status_label = ui.label("").classes("hmap-supporting-copy")

                            @ui.refreshable
                            def render_messages() -> None:
                                chat_panel.clear()
                                with chat_panel:
                                    if not history:
                                        ui.label(
                                            "Choose a suggested question or ask your own. "
                                            "Answers cite their tools, scope, and limitations."
                                        ).classes("hmap-supporting-copy")
                                    for role, text, meta in history:
                                        msg_cls = (
                                            "hb-msg-user" if role == "user" else "hb-msg-agent"
                                        )
                                        with ui.element("div").classes(msg_cls):
                                            ui.label(
                                                "You" if role == "user" else "HealthReach Assistant"
                                            ).classes("hb-msg-role")
                                            ui.label(text).classes("hb-msg-text")
                                            if meta is not None:
                                                mode_text = (
                                                    "LLM-assisted"
                                                    if meta.operating_mode
                                                    == AgentOperatingMode.LLM_ASSISTED
                                                    else "Deterministic"
                                                )
                                                ui.label(
                                                    f"Mode: {mode_text} · Scope: "
                                                    f"{meta.study_area_id or 'None'} · "
                                                    f"Tools: {len(meta.tool_calls)}"
                                                ).classes("hb-msg-meta")
                                                if meta.fallback_notice:
                                                    ui.label(meta.fallback_notice).classes(
                                                        "hmap-layer-note"
                                                    )
                                                if meta.evidence or meta.tool_calls:
                                                    with ui.expansion(
                                                        "Inspect tool execution, evidence & "
                                                        "limitations"
                                                    ).classes("w-full"):
                                                        for tc in meta.tool_calls:
                                                            ui.label(
                                                                f"Tool: {tc.tool_name} "
                                                                f"({tc.status})"
                                                            ).classes("hmap-layer-meta")
                                                        for ev in meta.evidence:
                                                            ui.label(
                                                                f"• [{ev.geographic_level} · "
                                                                f"{ev.classification}] {ev.title}: "
                                                                f"{ev.value_summary} "
                                                                f"({ev.source_reference})"
                                                            ).classes("hmap-limitation-item")
                                                        for lim in meta.limitations:
                                                            ui.label(f"Limitation: {lim}").classes(
                                                                "hmap-layer-note"
                                                            )

                            render_messages()

                            with ui.element("div").classes("hmap-panel"):
                                territory = (
                                    selected_area.administrative_region
                                    or selected_area.country_name
                                    if selected_area is not None
                                    else "this study area"
                                )
                                input_box = (
                                    ui.input(
                                        placeholder=(
                                            f"Ask about {territory} health burden, priorities, "
                                            "accessibility, or limitations..."
                                        )
                                    )
                                    .props('outlined dense aria-label="Message input"')
                                    .classes("w-full")
                                )
                                with ui.row().classes("gap-3"):
                                    send_btn = ui.button(
                                        "Send",
                                        icon="send",
                                        on_click=lambda: asyncio.create_task(
                                            submit_question(str(input_box.value or ""))
                                        ),
                                    ).props("color=primary")
                                    ui.button(
                                        "Clear & restart",
                                        icon="refresh",
                                        on_click=lambda: clear_chat(),
                                    ).props("outline")

                    def clear_chat() -> None:
                        history.clear()
                        reset_agent_session(session_id, principal)
                        status_label.set_text("Started a new conversation session.")
                        render_messages.refresh()

                    async def submit_question(raw_text: str) -> None:
                        question = raw_text.strip()
                        if not question:
                            return
                        input_box.set_value("")
                        send_btn.disable()
                        status_label.set_text("Running deterministic tools...")
                        history.append(("user", question, None))
                        render_messages.refresh()
                        try:
                            active_area_id = (
                                str(area_select.value)
                                if area_select is not None and area_select.value
                                else (selected_area.study_area_id if selected_area else None)
                            )
                            response = await asyncio.to_thread(
                                run_agent_turn,
                                AgentChatRequest(
                                    message=question,
                                    session_id=session_id,
                                    study_area_id=active_area_id,
                                ),
                                principal,
                            )
                            history.append(("assistant", response.answer, response))
                            status_label.set_text("")
                        except Exception:
                            logger.exception("Agent turn failed")
                            status_label.set_text("An error occurred while running the assistant.")
                        finally:
                            send_btn.enable()
                            render_messages.refresh()
