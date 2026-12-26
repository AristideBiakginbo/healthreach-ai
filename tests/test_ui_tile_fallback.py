from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_priority_chart_reserves_space_for_legend_and_axis() -> None:
    source = (ROOT / "app" / "ui" / "pages.py").read_text(encoding="utf-8")

    assert '"top": 0' in source
    assert '"top": 52' in source
    assert '"bottom": 48' in source
    assert '"nameLocation": "middle"' in source


def test_map_tile_fallback_is_accessible_and_preserves_local_context() -> None:
    health_map = (ROOT / "app" / "ui" / "health_map.py").read_text(encoding="utf-8")
    map_workspace = (ROOT / "app" / "ui" / "map_workspace.py").read_text(encoding="utf-8")
    theme = (ROOT / "app" / "ui" / "theme.py").read_text(encoding="utf-8")

    assert 'document.querySelector(\'.hr-map-tile-state\')' in health_map
    assert "tileState.classList.add('visible')" in health_map
    assert 'role="status" aria-live="polite"' in map_workspace
    assert "Study-area boundaries and available local overlays remain visible" in map_workspace
    assert "Healthcare data has not been inferred" in map_workspace
    assert ".hr-map-tile-state.visible { display: flex; }" in theme


def test_map_search_configuration_filters_study_areas_by_authorization() -> None:
    source = (
        ROOT / "app" / "ui" / "map_workspace.py"
    ).read_text(encoding="utf-8")

    assert "can_access_study_area(" in source
    assert "if can_access_study_area(" in source
