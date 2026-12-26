"""Per-session state and overlay management for the map-centric workspace.

Nothing in this module is global: one ``WorkspaceState`` and one
``MapOverlayManager`` are created inside each authenticated ``/map`` page
request, so selections, filters, dialogs, and overlays cannot leak between
users or browser sessions.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.auth.models import Principal, Role


@dataclass(frozen=True, slots=True)
class ToolDefinition:
    """One navigation-rail tool and its authorization scope."""

    tool_id: str
    label: str
    icon: str
    description: str
    admin_only: bool = False
    primary: bool = True


TOOL_DEFINITIONS: tuple[ToolDefinition, ...] = (
    ToolDefinition("explore", "Explore", "explore", "Return to the full map canvas."),
    ToolDefinition("layers", "Layers", "layers", "Manage map layers and opacity."),
    ToolDefinition("ai", "Ask AI", "auto_awesome", "Ask evidence-grounded questions."),
    ToolDefinition(
        "burden", "Health Burden", "monitor_heart", "Inspect health indicators by level."
    ),
    ToolDefinition(
        "priority", "Health Priority", "insights", "Review priority scores and weights."
    ),
    ToolDefinition(
        "accessibility", "Accessibility", "route", "Inspect modeled travel-time access."
    ),
    ToolDefinition(
        "planning",
        "Resource Planning",
        "inventory_2",
        "Explore hypothetical planning scenarios.",
    ),
    ToolDefinition(
        "data", "Data Explorer", "storage", "Review datasets and import status."
    ),
    ToolDefinition(
        "admin",
        "Administration",
        "admin_panel_settings",
        "Manage organization users and platform status.",
        admin_only=True,
        primary=False,
    ),
    ToolDefinition(
        "account",
        "Account",
        "account_circle",
        "Review account and session actions.",
        primary=False,
    ),
)

TOOL_BY_ID: dict[str, ToolDefinition] = {tool.tool_id: tool for tool in TOOL_DEFINITIONS}
VALID_TOOLS: frozenset[str] = frozenset(TOOL_BY_ID)
ADMIN_ROLES: frozenset[Role] = frozenset(
    {Role.PLATFORM_ADMIN, Role.ORGANIZATION_ADMIN}
)


def allowed_tools(principal: Principal | None) -> tuple[ToolDefinition, ...]:
    """Return only tools the authenticated principal may open in the UI.

    Server-side API authorization remains authoritative; this function only
    prevents unauthorized controls from being rendered or opened by deep link.
    """
    if principal is None:
        return ()
    return tuple(
        tool
        for tool in TOOL_DEFINITIONS
        if not tool.admin_only or principal.role in ADMIN_ROLES
    )


def allowed_tool_ids(principal: Principal | None) -> frozenset[str]:
    return frozenset(tool.tool_id for tool in allowed_tools(principal))


@dataclass
class WorkspaceState:
    """Single authoritative, session-scoped UI state for the persistent map."""

    active_tool: str = "explore"
    active_panel: str | None = None
    active_dialog: dict[str, Any] | None = None
    selected_study_area: str | None = None
    selected_geographic_feature: dict[str, Any] | None = None
    selected_facility: dict[str, Any] | None = None
    active_layers: dict[str, bool] = field(default_factory=dict)
    layer_opacity: dict[str, float] = field(default_factory=dict)
    map_center: tuple[float, float] | None = None
    map_zoom: float | None = None
    map_bounds: dict[str, float] | None = None
    active_filters: dict[str, Any] = field(default_factory=dict)
    current_analysis: dict[str, Any] = field(default_factory=dict)
    current_analysis_status: str = "idle"
    map_overlays: dict[str, dict[str, Any]] = field(default_factory=dict)
    basemap_opacity: float = 1.0

    def __post_init__(self) -> None:
        if self.active_tool not in VALID_TOOLS:
            self.active_tool = "explore"
        if self.active_panel not in (None, *VALID_TOOLS):
            self.active_panel = None
        self.layer_opacity["basemap"] = _clamp_opacity(self.basemap_opacity)

    # ---- tool and dialog lifecycle -------------------------------------------------
    def open_tool(self, tool_id: str) -> str:
        """Open a tool without touching geographic or layer state."""
        if tool_id not in VALID_TOOLS:
            raise ValueError(f"Unknown workspace tool: {tool_id}")
        self.active_tool = tool_id
        self.active_panel = None if tool_id == "explore" else tool_id
        self.active_dialog = None
        return self.active_tool

    def close_panel(self) -> None:
        """Close the active side panel and return to Explore."""
        self.active_tool = "explore"
        self.active_panel = None

    @property
    def panel_open(self) -> bool:
        return self.active_panel is not None

    def open_dialog(self, dialog_type: str, **payload: Any) -> dict[str, Any]:
        if not dialog_type:
            raise ValueError("A dialog type is required.")
        self.active_dialog = {"type": dialog_type, **payload}
        return self.active_dialog

    def close_dialog(self) -> None:
        self.active_dialog = None

    # ---- study area and map view ---------------------------------------------------
    def select_study_area(self, study_area_id: str | None) -> None:
        if self.selected_study_area != study_area_id:
            self.selected_facility = None
            self.selected_geographic_feature = None
            self.current_analysis = {}
            self.current_analysis_status = "idle"
            self.map_overlays.clear()
        self.selected_study_area = study_area_id

    def update_map_view(
        self,
        center: tuple[float, float] | None = None,
        zoom: float | None = None,
        bounds: dict[str, float] | None = None,
    ) -> None:
        if center is not None:
            self.map_center = (float(center[0]), float(center[1]))
        if zoom is not None:
            self.map_zoom = float(zoom)
        if bounds is not None:
            self.map_bounds = {
                key: float(bounds[key])
                for key in ("south", "west", "north", "east")
                if key in bounds
            }

    def clear_selection(self) -> None:
        self.selected_geographic_feature = None
        self.selected_facility = None

    def select_facility(self, facility: dict[str, Any]) -> None:
        self.selected_facility = dict(facility)
        self.selected_geographic_feature = {"kind": "facility", **dict(facility)}

    def select_feature(self, feature: dict[str, Any]) -> None:
        self.selected_geographic_feature = dict(feature)
        if feature.get("kind") != "facility":
            self.selected_facility = None

    # ---- layers and overlays -------------------------------------------------------
    def initialize_layers(self, visible: dict[str, bool]) -> None:
        self.active_layers = {str(key): bool(value) for key, value in visible.items()}
        for layer_id in self.active_layers:
            self.layer_opacity.setdefault(layer_id, 1.0)

    def set_layer_visibility(self, layer_id: str, visible: bool) -> None:
        self.active_layers[str(layer_id)] = bool(visible)

    def set_layer_opacity(self, layer_id: str, opacity: float) -> float:
        value = _clamp_opacity(opacity)
        self.layer_opacity[str(layer_id)] = value
        return value

    def visible_layers(self) -> tuple[str, ...]:
        return tuple(sorted(key for key, visible in self.active_layers.items() if visible))

    def set_analysis(
        self,
        key: str,
        value: Any,
        *,
        status: str = "ready",
        filter_values: dict[str, Any] | None = None,
    ) -> None:
        self.current_analysis[key] = value
        self.current_analysis_status = status
        if filter_values:
            self.active_filters.update(filter_values)

    def clear_analysis(self, key: str | None = None) -> None:
        if key is None:
            self.current_analysis.clear()
        else:
            self.current_analysis.pop(key, None)
        if not self.current_analysis:
            self.current_analysis_status = "idle"


def _clamp_opacity(value: float) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 1.0
    return max(0.0, min(1.0, number))


@dataclass
class MapOverlayManager:
    """Coordinates built-in layers with temporary, clearly labelled overlays."""

    state: WorkspaceState

    def activate_layer(self, layer_id: str) -> None:
        self.state.set_layer_visibility(layer_id, True)

    def deactivate_layer(self, layer_id: str) -> None:
        self.state.set_layer_visibility(layer_id, False)

    def set_opacity(self, layer_id: str, opacity: float) -> float:
        return self.state.set_layer_opacity(layer_id, opacity)

    def register_temporary(
        self,
        overlay_id: str,
        *,
        label: str,
        geojson: dict[str, Any],
        kind: str = "temporary",
        legend: tuple[dict[str, str], ...] = (),
        provenance: str = "",
    ) -> None:
        self.state.map_overlays[overlay_id] = {
            "id": overlay_id,
            "label": label,
            "geojson": geojson,
            "kind": kind,
            "active": True,
            "legend": list(legend),
            "provenance": provenance,
        }

    def update_temporary(self, overlay_id: str, **updates: Any) -> None:
        if overlay_id in self.state.map_overlays:
            self.state.map_overlays[overlay_id].update(updates)

    def activate_temporary(self, overlay_id: str) -> None:
        if overlay_id in self.state.map_overlays:
            self.state.map_overlays[overlay_id]["active"] = True

    def deactivate_temporary(self, overlay_id: str) -> None:
        if overlay_id in self.state.map_overlays:
            self.state.map_overlays[overlay_id]["active"] = False

    def remove_temporary(self, overlay_id: str) -> None:
        self.state.map_overlays.pop(overlay_id, None)

    def clear_temporary(self) -> None:
        self.state.map_overlays.clear()

    def active_temporary_ids(self) -> tuple[str, ...]:
        return tuple(
            overlay_id
            for overlay_id, overlay in self.state.map_overlays.items()
            if overlay.get("active")
        )
