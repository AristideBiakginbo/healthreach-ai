# ruff: noqa: E501
"""Leaflet initialization helpers for the map-first HealthReach workspace.

This module deliberately contains only presentation logic. It reads the
already-validated ``HealthMapBundle`` and emits safe client-side layer code.
"""

from __future__ import annotations

import json

from nicegui.elements.leaflet import Leaflet
from nicegui.elements.leaflet.leaflet_layers import TileLayer

from app.config import get_settings
from app.data_engineering.catalog import list_catalog, list_study_areas
from app.domain.study_area import StudyArea
from app.ui.health_map_service import (
    COLOR_BOUNDARY,
    COLOR_CANDIDATE_SITE,
    HealthMapBundle,
    LayerStatus,
    MapLayerMeta,
    map_layer_js_payload,
)
from app.ui.resource_planning_service import json_for_map
from app.ui.study_area_selection import select_default_study_area

__all__ = [
    "build_layer_toggle_js",
    "build_leaflet_init_js",
    "classification_badge_class",
    "configure_basemap",
    "get_settings",
    "layer_status_label",
    "list_catalog",
    "list_study_areas",
    "select_study_area",
]

_BASEMAP_URL = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"
_BASEMAP_ATTRIBUTION = (
    '&copy; <a href="https://www.openstreetmap.org/copyright">'
    "OpenStreetMap</a> contributors"
)

_STATUS_BADGE_META: dict[LayerStatus, tuple[str, str]] = {
    LayerStatus.AVAILABLE: ("Available", "hmap-badge-ok"),
    LayerStatus.STALE: ("Stale", "hmap-badge-warn"),
    LayerStatus.UNAVAILABLE: ("Unavailable", "hmap-badge-muted"),
    LayerStatus.INCOMPATIBLE: ("Incompatible", "hmap-badge-danger"),
}


def configure_basemap(map_widget: Leaflet) -> None:
    """Use OpenStreetMap's canonical HTTPS tile endpoint and attribution.

    NiceGUI's Leaflet constructor still adds the legacy ``{s}.tile.osm.org``
    template. Updating the already-created tile layer before the page is sent
    avoids duplicate layers, deprecated hostnames, and an extra tile request.
    Only background map tiles change; local healthcare layers are untouched.
    """
    for layer in map_widget.layers:
        if not isinstance(layer, TileLayer):
            continue
        if "tile" not in layer.url_template or "osm.org" not in layer.url_template:
            continue
        layer.url_template = _BASEMAP_URL
        options = dict(layer.options)
        options.update(
            {
                "attribution": _BASEMAP_ATTRIBUTION,
                "maxZoom": 19,
                "crossOrigin": True,
            }
        )
        layer.options = options


def build_leaflet_init_js(map_element_id: int, bundle: HealthMapBundle) -> str:
    """Return JS that initializes ordered Leaflet layers, panes, and interactions."""
    payload_json = map_layer_js_payload(bundle)
    bounds_js = (
        json_for_map(
            {
                "south": bundle.bounds[0][0],
                "west": bundle.bounds[0][1],
                "north": bundle.bounds[1][0],
                "east": bundle.bounds[1][1],
            }
        )
        if bundle.bounds is not None
        else "null"
    )
    center_js = (
        json.dumps([bundle.center[0], bundle.center[1]], separators=(",", ":"))
        if bundle.center
        else "null"
    )
    return (
        "(function() {"
        f" const el = getElement({map_element_id});"
        " if (!el || !el.map) return;"
        " const map = el.map;"
        " window.__hrMaps = window.__hrMaps || {};"
        f" const key = {map_element_id};"
        " if (window.__hrMaps[key]) {"
        "   Object.values(window.__hrMaps[key].layers).forEach(function(lyr) {"
        "     try { map.removeLayer(lyr); } catch (e) {}"
        "   });"
        " }"
        " function ensurePane(name, z) {"
        "   if (!map.getPane(name)) { const p = map.createPane(name); p.style.zIndex = String(z); }"
        " }"
        " ensurePane('hrBoundaryPane', 350);"
        " ensurePane('hrSurfacePane', 410);"
        " ensurePane('hrFacilitiesPane', 620);"
        " ensurePane('hrOptimizationPane', 650);"
        f" const payload = {payload_json};"
        " const layers = {};"
        " Object.entries(payload).forEach(function(entry) {"
        "   const id = entry[0];"
        "   const spec = entry[1];"
        "   let lyr = null;"
        "   if (id === 'boundary') {"
        "     lyr = L.geoJSON(spec.data, {"
        "       pane: 'hrBoundaryPane',"
        "       style: function() {"
        f"         return {{color: '{COLOR_BOUNDARY}', weight: 2.5,"
        f" fillColor: '{COLOR_BOUNDARY}', fillOpacity: 0.03}};"
        "       },"
        "       onEachFeature: function(f, l) {"
        "         if (f.properties && f.properties.tooltip)"
        "           l.bindTooltip(f.properties.tooltip, {sticky: true});"
        "         l.on('click', function(e) {"
        "           if (window.L && e && e.originalEvent) L.DomEvent.stopPropagation(e);"
        "           if (window.HRWorkspace && document.querySelector('.hr-app.map-center') && window.HRWorkspace.selectArea) {"
        "             window.HRWorkspace.selectArea();"
        "           } else if (window.HRUI && window.HRUI.openAreaContext) {"
        "             window.HRUI.openAreaContext();"
        "           }"
        "         });"
        "       }"
        "     });"
        "   } else if (id === 'population' || id === 'accessibility' || id === 'priority') {"
        "     lyr = L.geoJSON(spec.data, {"
        "       pane: 'hrSurfacePane',"
        "       pointToLayer: function(f, latlng) {"
        "         const c = (f.properties && f.properties.color) || '#0D9488';"
        "         return L.circleMarker(latlng, {pane: 'hrSurfacePane', radius: 7,"
        "           color: '#FFFFFF', weight: 1, fillColor: c, fillOpacity: 0.8});"
        "       },"
        "       style: function(f) {"
        "         const c = (f.properties && f.properties.color) || '#94A3B8';"
        "         return {color: '#FFFFFF', weight: 0.45, fillColor: c, fillOpacity: 0.72};"
        "       },"
        "       onEachFeature: function(f, l) {"
        "         if (f.properties && f.properties.tooltip)"
        "           l.bindTooltip(f.properties.tooltip, {sticky: true});"
        "         l.on('click', function(e) {"
        "           if (window.L && e && e.originalEvent) L.DomEvent.stopPropagation(e);"
        "           if (window.HRWorkspace && document.querySelector('.hr-app.map-center') && window.HRWorkspace.selectOverlayFeature) {"
        "             window.HRWorkspace.selectOverlayFeature(id, f.properties || {});"
        "           }"
        "         });"
        "       }"
        "     });"
        "   } else if (id === 'facilities') {"
        "     lyr = L.geoJSON(spec.data, {"
        "       pane: 'hrFacilitiesPane',"
        "       pointToLayer: function(f, latlng) {"
        "         const c = (f.properties && f.properties.color) || '#2563EB';"
        "         return L.circleMarker(latlng, {pane: 'hrFacilitiesPane', radius: 6,"
        "           color: '#FFFFFF', weight: 2, fillColor: c, fillOpacity: 0.98});"
        "       },"
        "       onEachFeature: function(f, l) {"
        "         if (f.properties && f.properties.tooltip) l.bindTooltip(f.properties.tooltip);"
        "         l.on('click', function(e) {"
        "           if (window.L && e && e.originalEvent) L.DomEvent.stopPropagation(e);"
        "           if (window.HRWorkspace && document.querySelector('.hr-app.map-center') && window.HRWorkspace.selectFacility && f.properties) {"
        "             window.HRWorkspace.selectFacility(f.properties.index);"
        "           } else if (window.HRUI && window.HRUI.openFacility && f.properties) {"
        "             window.HRUI.openFacility(f.properties.index);"
        "           }"
        "         });"
        "         if (l.getElement && l.getElement()) { l.getElement().style.cursor = 'pointer'; }"
        "       }"
        "     });"
        "   } else if (id === 'optimization') {"
        "     lyr = L.geoJSON(spec.data, {"
        "       pane: 'hrOptimizationPane',"
        "       pointToLayer: function(f, latlng) {"
        f"         const c = (f.properties && f.properties.color) || '{COLOR_CANDIDATE_SITE}';"
        "         return L.circleMarker(latlng, {pane: 'hrOptimizationPane', radius: 9,"
        "           color: '#78350F', weight: 2.5, fillColor: c, fillOpacity: 0.9,"
        "           dashArray: '3 2'});"
        "       },"
        "       onEachFeature: function(f, l) {"
        "         if (f.properties && f.properties.tooltip) l.bindTooltip(f.properties.tooltip);"
        "       }"
        "     });"
        "   }"
        "   if (lyr) {"
        "     layers[id] = lyr;"
        "     if (spec.visible) lyr.addTo(map);"
        "   }"
        " });"
        f" const initialCenter = {center_js} || [map.getCenter().lat, map.getCenter().lng];"
        " window.__hrMaps[key] = {map: map, layers: layers, bounds: "
        + bounds_js
        + ", homeCenter: initialCenter, homeZoom: 8};"
        " if (window.HRWorkspace && window.HRWorkspace.onMapReady) window.HRWorkspace.onMapReady(key);"
        " const tileState = document.querySelector('.hr-map-tile-state');"
        " const tileLoading = document.querySelector('.hr-map-tile-loading');"
        " let basemapLayer = null;"
        " map.eachLayer(function(layer) {"
        "   if (!basemapLayer && layer instanceof L.TileLayer) basemapLayer = layer;"
        " });"
        " if (tileState && basemapLayer) {"
        "   let lastTileLoadAt = 0;"
        "   let failedStreak = 0;"
        "   let failureTimer = null;"
        "   const hideTileWarning = function() { tileState.classList.remove('visible'); };"
        "   const setTileLoading = function(loading) {"
        "     if (tileLoading) tileLoading.classList.toggle('visible', loading && lastTileLoadAt === 0);"
        "   };"
        "   const settleTileState = function() {"
        "     failureTimer = null;"
        "     if (failedStreak < 2) return;"
        "     const age = Date.now() - lastTileLoadAt;"
        "     const loading = typeof basemapLayer.isLoading === 'function' && basemapLayer.isLoading();"
        "     if (lastTileLoadAt > 0 && age < 2500) {"
        "       failureTimer = window.setTimeout(settleTileState, 2600 - age);"
        "       return;"
        "     }"
        "     if (!loading && (lastTileLoadAt === 0 || age >= 2500)) {"
        "       tileState.classList.add('visible');"
        "       if (tileLoading) tileLoading.classList.remove('visible');"
        "     }"
        "   };"
        "   basemapLayer.on('loading', function() { setTileLoading(true); });"
        "   basemapLayer.on('tileload', function() {"
        "     lastTileLoadAt = Date.now();"
        "     failedStreak = 0;"
        "     if (failureTimer) { window.clearTimeout(failureTimer); failureTimer = null; }"
        "     hideTileWarning();"
        "     if (tileLoading) tileLoading.classList.remove('visible');"
        "   });"
        "   basemapLayer.on('tileerror', function() {"
        "     failedStreak += 1;"
        "     if (failedStreak >= 2 && !failureTimer) failureTimer = window.setTimeout(settleTileState, 1800);"
        "   });"
        "   basemapLayer.on('load', function() {"
        "     if (tileLoading) tileLoading.classList.remove('visible');"
        "     if (lastTileLoadAt > 0) { failedStreak = 0; hideTileWarning(); }"
        "   });"
        "   if (tileLoading) tileLoading.classList.add('visible');"
        "   window.setTimeout(function() {"
        "     if (!lastTileLoadAt && failedStreak === 0) {"
        "       const loading = typeof basemapLayer.isLoading === 'function' && basemapLayer.isLoading();"
        "       if (!loading) tileState.classList.add('visible');"
        "       if (tileLoading) tileLoading.classList.remove('visible');"
        "     }"
        "   }, 4200);"
        " }"
        f" const b = {bounds_js};"
        " if (b) {"
        "   if (window.HRUI && window.HRUI.fitMap) {"
        "     window.HRUI.fitMap(window.__hrMaps[key], false);"
        "   } else {"
        "     map.fitBounds([[b.south, b.west], [b.north, b.east]], {padding: [24, 24]});"
        "   }"
        " }"
        "})();"
    )


def build_layer_toggle_js(map_element_id: int, layer_id: str, visible: bool) -> str:
    """Return safe JS that toggles one named layer on an initialized Leaflet map."""
    safe_layer = json_for_map({"id": layer_id})
    visible_js = "true" if visible else "false"
    return (
        "(function() {"
        f" const state = window.__hrMaps && window.__hrMaps[{map_element_id}];"
        " if (!state || !state.map || !state.layers) return;"
        f" const id = ({safe_layer}).id;"
        " const lyr = state.layers[id];"
        " if (!lyr) return;"
        f" if ({visible_js}) {{"
        "   if (!state.map.hasLayer(lyr)) lyr.addTo(state.map);"
        " } else {"
        "   if (state.map.hasLayer(lyr)) state.map.removeLayer(lyr);"
        " }"
        "})();"
    )


def layer_status_label(meta: MapLayerMeta) -> tuple[str, str]:
    """Return the visible status label and style class for a layer."""
    if meta.status == LayerStatus.AVAILABLE and meta.is_historical:
        return "Historical", "hmap-badge-warn"
    return _STATUS_BADGE_META[meta.status]


def classification_badge_class(kind: str) -> str:
    """Return a semantic badge style for the bundle's classification."""
    if kind == "real":
        return "hmap-badge-ok"
    if kind == "synthetic":
        return "hmap-badge-warn"
    if kind == "mixed":
        return "hmap-badge-danger"
    return "hmap-badge-muted"


def select_study_area(
    areas: tuple[StudyArea, ...],
    requested_id: str | None,
    default_id: str | None,
) -> StudyArea | None:
    """Select a requested authorized area or the existing default preference."""
    if not areas:
        return None
    if requested_id:
        match = next((area for area in areas if area.study_area_id == requested_id), None)
        if match is not None:
            return match
    records = tuple(list_catalog())
    selected = select_default_study_area(areas, records, default_id)
    if selected is not None:
        return selected
    return min(areas, key=lambda area: (area.study_area_id.casefold(), area.study_area_id))
