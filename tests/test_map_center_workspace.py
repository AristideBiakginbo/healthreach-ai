"""Unit and server-render checks for the persistent map-centric workspace."""

from pathlib import Path

from fastapi.testclient import TestClient

from app.auth.models import Principal, Role
from app.main import app
from app.ui.workspace_assets import WORKSPACE_JS
from app.ui.workspace_state import (
    MapOverlayManager,
    WorkspaceState,
    allowed_tool_ids,
)

ROOT = Path(__file__).resolve().parents[1]


def _principal(role: Role) -> Principal:
    return Principal(
        user_id="test-user",
        email="person@example.test",
        display_name="Test Person",
        organization_id="test-org",
        organization_name="Test Organization",
        role=role,
    )


def test_admin_tools_are_role_gated_in_rail_model() -> None:
    admin_roles = (Role.PLATFORM_ADMIN, Role.ORGANIZATION_ADMIN)
    ordinary_roles = (Role.HEALTH_ANALYST, Role.VIEWER)
    for role in admin_roles:
        assert "admin" in allowed_tool_ids(_principal(role))
    for role in ordinary_roles:
        tools = allowed_tool_ids(_principal(role))
        assert "admin" not in tools
        assert {"explore", "layers", "ai", "planning", "account"} <= tools
    assert allowed_tool_ids(None) == frozenset()


def test_tool_switching_preserves_context_and_dialog_is_separate() -> None:
    state = WorkspaceState()
    state.select_study_area("area-a")
    state.initialize_layers({"boundary": True, "facilities": True, "accessibility": False})
    state.update_map_view(
        (31.5, -6.5), 10.0, {"south": 30.0, "west": -8.0, "north": 33.0, "east": -4.0}
    )
    state.active_filters["burden_level"] = "country"
    state.set_analysis("priority_result", {"score": 65.8})
    state.set_layer_opacity("accessibility", 0.55)

    state.open_tool("layers")
    assert state.active_panel == "layers"
    state.open_dialog("planning_run", p=1)
    assert state.active_dialog == {"type": "planning_run", "p": 1}
    state.open_tool("planning")
    assert state.active_tool == "planning"
    assert state.active_panel == "planning"
    assert state.active_dialog is None
    assert state.selected_study_area == "area-a"
    assert state.map_center == (31.5, -6.5)
    assert state.map_zoom == 10.0
    assert state.active_layers["accessibility"] is False
    assert state.layer_opacity["accessibility"] == 0.55
    assert state.active_filters["burden_level"] == "country"
    assert state.current_analysis["priority_result"] == {"score": 65.8}

    state.close_panel()
    assert state.active_tool == "explore"
    assert state.active_panel is None
    assert state.map_zoom == 10.0
    assert state.active_layers["boundary"] is True


def test_state_and_overlay_manager_are_isolated_per_instance() -> None:
    first = WorkspaceState()
    second = WorkspaceState()
    first.select_study_area("area-a")
    second.select_study_area("area-b")
    first.initialize_layers({"boundary": True})
    second.initialize_layers({"boundary": False})
    first.set_layer_opacity("boundary", 0.4)
    first.select_facility({"index": 4, "name": "Clinic A"})
    first.set_analysis("ai_last_intent", "priority_assessment")
    assert second.selected_study_area == "area-b"
    assert second.active_layers["boundary"] is False
    assert second.layer_opacity["boundary"] == 1.0
    assert second.selected_facility is None
    assert second.current_analysis == {}


def test_overlay_manager_separates_layers_and_temporary_results() -> None:
    state = WorkspaceState()
    state.initialize_layers({"boundary": True, "facilities": True})
    manager = MapOverlayManager(state)
    manager.activate_layer("facilities")
    assert state.active_layers["facilities"] is True
    overlay = {
        "type": "FeatureCollection",
        "features": [],
    }
    manager.register_temporary(
        "planning-result",
        label="Optimization result (temporary)",
        geojson=overlay,
        legend=({"label": "Returned hypothetical site", "color": "#D97706"},),
        provenance="Returned by the existing optimization API",
    )
    assert manager.active_temporary_ids() == ("planning-result",)
    assert state.active_layers["boundary"] is True
    manager.update_temporary("planning-result", label="Updated result")
    assert state.map_overlays["planning-result"]["label"] == "Updated result"
    manager.deactivate_temporary("planning-result")
    assert manager.active_temporary_ids() == ()
    assert "planning-result" in state.map_overlays
    manager.activate_temporary("planning-result")
    assert manager.active_temporary_ids() == ("planning-result",)
    manager.remove_temporary("planning-result")
    assert state.map_overlays == {}
    assert state.active_layers["facilities"] is True


def test_workspace_state_clamps_opacity_and_clears_context_on_area_change() -> None:
    state = WorkspaceState()
    state.select_study_area("area-a")
    state.select_feature({"kind": "area", "id": "area-a"})
    state.set_analysis("priority_result", {"score": 50})
    state.map_overlays["temporary"] = {"active": True}
    assert state.set_layer_opacity("priority", 8.0) == 1.0
    assert state.set_layer_opacity("priority", -3.0) == 0.0
    state.select_study_area("area-b")
    assert state.selected_geographic_feature is None
    assert state.selected_facility is None
    assert state.current_analysis == {}
    assert state.map_overlays == {}
    assert state.layer_opacity["priority"] == 0.0


def test_browser_bridge_exposes_map_overlay_and_history_contracts() -> None:
    required = (
        "WS.getState =",
        "WS.setLayerVisible =",
        "WS.setLayerOpacity =",
        "WS.setOverlayOpacity =",
        "WS.registerOverlay =",
        "WS.updateOverlay =",
        "WS.removeOverlay =",
        "WS.clearOverlays =",
        "WS.setOverlayVisible =",
        "WS.onMapReady =",
        "WS.pushTool =",
        "WS.openCondition =",
        "window.addEventListener('popstate'",
        "emit('hr_map_view_changed'",
        "emit('hr_feature_selected'",
        "emit('hr_open_indicator'",
    )
    for marker in required:
        assert marker in WORKSPACE_JS
    assert "state.wsOverlays[id] = layer" in WORKSPACE_JS
    assert "history.replaceState" in WORKSPACE_JS
    assert "state.layers[id].removeFrom" in WORKSPACE_JS
    assert "state.wsOverlays[id]" in WORKSPACE_JS


def test_map_center_mounts_map_outside_refreshable_panel() -> None:
    source = (ROOT / "app" / "ui" / "map_center.py").read_text(encoding="utf-8")
    assert 'root.props(f\'data-active-tool="{tool_id}"\')' in source
    assert 'root.props(\'data-active-tool="explore"\')' in source
    assert "@ui.refreshable\n        def render_panel()" in source
    assert "map_widget = ui.leaflet(" in source
    health_map_source = (ROOT / "app" / "ui" / "health_map.py").read_text(encoding="utf-8")
    assert "window.HRWorkspace && window.HRWorkspace.onMapReady" in health_map_source
    assert "window.HRWorkspace.onMapReady(key)" in health_map_source
    assert "https://tile.openstreetmap.org/{z}/{x}/{y}.png" in health_map_source
    assert "set_layer_visibility(" in source
    assert "state.current_analysis" in source
    assert "MapOverlayManager(state)" in source
    assert "allowed_tool_ids(principal)" in source
    assert "principal is None" in source
    # The on-demand pattern must not restore eager all-area input fetching.
    assert "get_optimization_inputs(selected_id)" in source
    assert "get_optimization_inputs(area" not in source


def test_authenticated_map_workspace_serves_persistent_shell_and_tools() -> None:
    client = TestClient(app)
    response = client.get("/map?study_area_id=morocco-azilal")
    assert response.status_code == 200
    body = response.text
    for marker in (
        '"class":["hr-app","map-center"]',
        '"data-active-tool":"explore"',
        '"aria-label":"Map workspace tools"',
        '"data-tool":"explore"',
        '"data-tool":"layers"',
        '"data-tool":"ai"',
        '"data-tool":"burden"',
        '"data-tool":"priority"',
        '"data-tool":"accessibility"',
        '"data-tool":"planning"',
        '"data-tool":"data"',
        '"data-tool":"admin"',
        '"data-tool":"account"',
        '"id":"ws-panel"',
        '"id":"ws-detail-drawer"',
        '"tag":"nicegui-leaflet"',
        "hr-workspace-config",
        "Health priority index",
        "Study-area boundaries and available local overlays remain visible",
    ):
        assert marker in body
    assert body.count('"tag":"nicegui-leaflet"') == 1
    assert '"class":["ws-panel","ws-panel-layers"]' in body
    assert '"aria-hidden":"true","inert":true' in body


def test_tool_deep_link_restores_initial_panel_without_changing_map_markup() -> None:
    client = TestClient(app)
    response = client.get("/map?study_area_id=morocco-azilal&tool=ai")
    assert response.status_code == 200
    body = response.text
    assert '"class":["hr-app","map-center","ws-panel-open"]' in body
    assert '"data-active-tool":"ai"' in body
    assert '"data-tool":"ai"' in body
    assert '"class":["ws-panel","ws-panel-ai"]' in body
    assert "Ask about this study area" in body
    assert body.count('"tag":"nicegui-leaflet"') == 1

    fallback = client.get("/map?study_area_id=morocco-azilal&tool=not-a-tool")
    assert fallback.status_code == 200
    assert '"data-active-tool":"explore"' in fallback.text
    assert '"class":["hr-app","map-center","ws-panel-open"]' not in fallback.text
    assert '"class":["ws-panel","ws-panel-layers"]' in fallback.text
