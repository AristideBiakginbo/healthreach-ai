# ruff: noqa: E501
"""CSS and browser bridge for the persistent map-centric workspace.

The JavaScript bridge is intentionally small and presentation-only. It manages
the already-mounted Leaflet instance, layer opacity, temporary overlays, URL
state, and client events; authorization and analytical work stay on the server.
"""

from __future__ import annotations

WORKSPACE_CSS = r"""
/* ===================== Map-centric workspace ===================== */
.hr-app.map-center { display: flex; flex-direction: column; background: #E7EFF5; }
.map-center .ws-body { position: relative; display: flex; flex: 1; width: 100%; min-height: 0; min-width: 0; }
.map-center .ws-map-stage { flex: 1; height: 100%; min-width: 0; min-height: 0; }
.ws-rail-host { flex: 0 0 64px; width: 64px; min-width: 64px; height: 100%; z-index: 1450; }
.ws-rail { position: relative; display: flex; flex-direction: column; align-items: center; gap: 2px; width: 64px; height: 100%; padding: 10px 4px; overflow: visible; background: linear-gradient(180deg, #0B2545 0%, #081C35 100%); box-shadow: inset -1px 0 rgba(255, 255, 255, 0.045); }
.ws-tool.q-btn { position: relative; flex: none; width: 48px !important; height: 46px !important; min-width: 48px !important; min-height: 46px !important; padding: 0 !important; margin: 0 !important; border-radius: 11px !important; color: #8FAAC2 !important; background: transparent !important; box-shadow: none !important; transition: background 140ms ease, color 140ms ease; }
.ws-tool.q-btn .q-icon, .ws-tool.q-btn .q-focus-helper { font-size: 21px !important; }
.ws-tool.q-btn:hover { color: #E7F7FA !important; background: rgba(255, 255, 255, 0.075) !important; }
.ws-tool.q-btn:focus-visible { outline: 2px solid #5EEAD4 !important; outline-offset: -2px !important; }
.ws-tool.q-btn.ws-active { color: #7DE8DD !important; background: linear-gradient(135deg, rgba(45, 212, 191, 0.2), rgba(14, 165, 233, 0.1)) !important; }
.ws-tool.q-btn.ws-active::before { content: ""; position: absolute; left: -4px; top: 11px; bottom: 11px; width: 3px; border-radius: 3px; background: #2DD4BF; }
.ws-tool.q-btn::after { content: attr(data-tip); position: absolute; left: calc(100% + 12px); top: 50%; z-index: 3200; padding: 7px 10px; border: 1px solid rgba(154, 203, 223, 0.18); border-radius: 8px; background: #0B1F3A; color: #F2FAFF; box-shadow: 0 8px 22px rgba(6, 21, 40, 0.25); font: 600 11px/1.2 var(--hr-font-body); white-space: nowrap; opacity: 0; pointer-events: none; transform: translate(-5px, -50%); transition: opacity 120ms ease, transform 120ms ease; }
.ws-tool.q-btn:hover::after, .ws-tool.q-btn:focus-visible::after { opacity: 1; transform: translate(0, -50%); }
.ws-rail-spacer { flex: 1 1 auto; min-height: 6px; }
.ws-rail-divider { width: 26px; height: 1px; flex: none; margin: 4px 0; background: rgba(255, 255, 255, 0.11); }

/* Right contextual side panel */
.ws-panel { position: absolute; top: 14px; right: 14px; bottom: 14px; z-index: 1150; display: none; flex-direction: column; width: min(430px, calc(100% - 28px)); overflow: hidden; border: 1px solid rgba(210, 225, 236, 0.98); border-radius: 20px; background: #FFFFFF; box-shadow: 0 26px 64px rgba(8, 31, 55, 0.25); }
.hr-app.ws-panel-open .ws-panel { display: flex; animation: hrPanelIn 220ms cubic-bezier(0.2, 0.75, 0.2, 1); }
.ws-panel-header { flex: none; display: flex; align-items: flex-start; justify-content: space-between; gap: 12px; padding: 17px 16px 13px 20px; border-bottom: 1px solid #E8EFF5; background: linear-gradient(180deg, #F8FBFE, #FFFFFF); }
.ws-panel-heading { min-width: 0; }
.ws-panel-eyebrow { display: block; margin-bottom: 4px; color: #0F766E; font-size: 9.5px; font-weight: 800; letter-spacing: 0.105em; text-transform: uppercase; }
.ws-panel-title { margin: 0; color: var(--hr-navy-800); font-family: var(--hr-font-display); font-size: 21px; font-weight: 800; line-height: 1.15; letter-spacing: -0.032em; }
.ws-panel-subtitle { display: block; margin-top: 4px; color: #6B8298; font-size: 11px; line-height: 1.45; }
.ws-panel-body { flex: 1; min-height: 0; overflow-y: auto; overflow-x: hidden; overscroll-behavior: contain; display: flex; flex-direction: column; gap: 13px; padding: 15px 17px 22px; scrollbar-width: thin; scrollbar-color: #C9DBE6 transparent; }
.ws-panel-body > * { flex-shrink: 0; }
.ws-panel-body > .hmap-panel, .ws-panel-body .context-section { margin: 0; }
.ws-section-title { margin: 0; color: #1A3853; font-family: var(--hr-font-display); font-size: 12.5px; font-weight: 750; letter-spacing: -0.01em; }
.ws-muted { margin: 0; color: #617A90; font-size: 11px; line-height: 1.58; }
.ws-card { padding: 12px 13px; border: 1px solid #E1EBF2; border-radius: 12px; background: #F8FBFD; }
.ws-card-warn { border-color: #F0D9AD; background: #FFF8E9; color: #774A0C; }
.ws-card-ok { border-color: #BEE6DE; background: #EEF9F6; color: #165C52; }
.ws-card-error { border-color: #F0C7C1; background: #FEF0EE; color: #962D24; }
.ws-actions { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
.ws-actions .q-btn { min-height: 36px; font-size: 11.5px; }
.ws-action-secondary { color: #0B607A !important; border: 1px solid #C9DDE8 !important; background: #F8FBFD !important; }
.ws-action-primary { color: #FFFFFF !important; background: linear-gradient(135deg, #0F6E8C, #0C526E) !important; box-shadow: 0 6px 16px rgba(15, 110, 140, 0.18); }
.ws-kpi-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; }
.ws-data-alert { position: absolute; top: 142px; left: 18px; z-index: 1080; width: min(410px, calc(100% - 36px)); margin: 0; box-shadow: 0 10px 26px rgba(8, 31, 55, 0.16); }
.ws-kpi { min-width: 0; padding: 11px 12px 10px; border: 1px solid #E3ECF3; border-radius: 11px; background: linear-gradient(180deg, #FAFCFE, #F4F9FC); }
.ws-kpi-label { display: block; color: #6B8298; font-size: 9px; font-weight: 750; letter-spacing: 0.055em; text-transform: uppercase; line-height: 1.3; }
.ws-kpi-value { display: block; margin-top: 4px; color: var(--hr-navy-800); font-family: var(--hr-font-display); font-size: 21px; font-weight: 800; line-height: 1.15; letter-spacing: -0.035em; font-variant-numeric: tabular-nums; overflow-wrap: anywhere; }
.ws-kpi-note { display: block; margin-top: 4px; color: #71899D; font-size: 9.5px; line-height: 1.4; }
.ws-form-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 9px 10px; }
.ws-form-grid .q-field { width: 100%; min-width: 0; }
.ws-form-grid .ws-form-full { grid-column: 1 / -1; }
.ws-layer-row { padding: 11px 1px 12px; border-bottom: 1px solid #EDF2F6; }
.ws-layer-row:last-child { border-bottom: 0; }
.ws-layer-head { display: flex; align-items: flex-start; gap: 8px; }
.ws-layer-head .q-checkbox { flex: 1; min-width: 0; padding: 0; }
.ws-layer-head .q-checkbox__label { color: #1C3853; font-size: 12.5px; font-weight: 650; line-height: 1.35; }
.ws-layer-meta { margin: 2px 0 0 34px; color: #7A91A5; font-size: 10.5px; line-height: 1.5; }
.ws-opacity-row { display: flex; align-items: center; gap: 8px; margin: 7px 0 0 34px; color: #647D93; font-size: 10px; }
.ws-opacity-row .q-slider { flex: 1; min-width: 0; }
.ws-opacity-value { flex: none; width: 32px; text-align: right; font-weight: 650; color: #2C4A63; font-variant-numeric: tabular-nums; }
.ws-layer-details { margin: 3px 0 0 34px !important; border: 0 !important; background: transparent !important; color: #647D93 !important; box-shadow: none !important; }
.ws-layer-details .q-item { min-height: 28px !important; padding: 0 2px !important; color: #627D94; }
.ws-layer-details .q-item__label { padding: 0 !important; font-size: 10.5px !important; font-weight: 550; }
.ws-layer-details .q-expansion-item__content { padding: 3px 2px 7px; display: flex; flex-direction: column; gap: 4px; }
.ws-layer-details .q-expansion-item__toggle-icon { font-size: 17px; color: #7890A5; }
.ws-overlay-chip { display: inline-flex; align-items: center; gap: 5px; padding: 3px 7px; border-radius: 6px; background: #FFF4DF; color: #8A530B; border: 1px solid #F1DDB5; font-size: 9.5px; font-weight: 700; }
.ws-table-wrap { width: 100%; max-width: 100%; overflow-x: auto; border: 1px solid #E1EBF2; border-radius: 11px; background: #FFFFFF; }
.ws-table { width: 100%; min-width: 520px; border-collapse: collapse; }
.ws-table th { padding: 8px 10px; background: #F3F8FB; color: #617A90; font-size: 9px; font-weight: 800; letter-spacing: 0.05em; text-align: left; text-transform: uppercase; white-space: nowrap; }
.ws-table td { padding: 8px 10px; border-top: 1px solid #EDF2F6; color: #27435D; font-size: 11px; vertical-align: top; }
.ws-table tr:hover td { background: #F8FBFD; }
.ws-trend { display: flex; align-items: flex-end; gap: 8px; height: 110px; padding: 12px 8px 0; border: 1px solid #E1EBF2; border-radius: 11px; background: #F8FBFD; }
.ws-trend-col { flex: 1; min-width: 0; height: 100%; display: flex; flex-direction: column; align-items: center; justify-content: flex-end; gap: 4px; }
.ws-trend-bar { width: min(100%, 34px); min-height: 3px; border-radius: 5px 5px 2px 2px; background: linear-gradient(180deg, #2DD4BF, #0F766E); }
.ws-trend-value { color: #173B55; font-size: 10px; font-weight: 750; }
.ws-trend-year { color: #71899D; font-size: 9px; }
.ws-detail-drawer { position: absolute; left: 18px; bottom: 18px; z-index: 1060; display: none; flex-direction: column; width: min(620px, calc(100% - 36px)); max-height: min(50%, 410px); overflow: hidden; border: 1px solid rgba(210, 225, 236, 0.98); border-radius: 18px; background: #FFFFFF; box-shadow: 0 24px 58px rgba(8, 31, 55, 0.25); }
.hr-app.ws-detail-open .ws-detail-drawer { display: flex; animation: hrPanelIn 220ms cubic-bezier(0.2, 0.75, 0.2, 1); }
.hr-app.ws-panel-open .ws-detail-drawer { width: min(620px, calc(100% - 468px)); }
.ws-detail-header { flex: none; display: flex; align-items: flex-start; justify-content: space-between; gap: 12px; padding: 14px 16px 11px 18px; border-bottom: 1px solid #E8EFF5; background: linear-gradient(180deg, #F8FBFE, #FFFFFF); }
.ws-detail-drawer::before { content: ""; align-self: center; flex: none; width: 36px; height: 4px; margin-top: 7px; border-radius: 4px; background: #D0DFE9; }
.ws-detail-title { margin: 0; color: var(--hr-navy-800); font-family: var(--hr-font-display); font-size: 19px; font-weight: 800; line-height: 1.15; letter-spacing: -0.03em; overflow-wrap: anywhere; }
.ws-detail-eyebrow { display: block; margin-bottom: 4px; color: #0F766E; font-size: 9px; font-weight: 800; letter-spacing: 0.1em; text-transform: uppercase; }
.ws-detail-subtitle { display: block; margin-top: 3px; color: #6B8298; font-size: 10.5px; line-height: 1.4; }
.ws-detail-scroll { flex: 1; min-height: 0; overflow-y: auto; overflow-x: hidden; padding: 14px 17px 18px; scrollbar-width: thin; scrollbar-color: #C9DBE6 transparent; }
.ws-detail-scroll .context-section:first-child { margin-top: 0; }
.ws-detail-scroll .priority-summary { max-width: 560px; }
.ws-detail-scroll .context-kpi-grid { grid-template-columns: repeat(4, minmax(0, 1fr)); }
.ws-detail-scroll .context-link-row { margin-top: 10px; }
.ws-detail-scroll .ai-cta { margin-top: 12px; max-width: 330px; }
.ws-facility-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; margin-top: 10px; }
.ws-facility-fact { padding: 9px 11px; border: 1px solid #E3ECF3; border-radius: 10px; background: #F8FBFD; }
.ws-facility-fact span { display: block; color: #70889D; font-size: 9px; font-weight: 700; letter-spacing: 0.05em; text-transform: uppercase; }
.ws-facility-fact strong { display: block; margin-top: 3px; color: #1B3853; font-size: 11.5px; font-weight: 650; overflow-wrap: anywhere; }
.ws-layer-feature-head { display: flex; align-items: center; gap: 10px; }
.ws-color-dot { flex: none; width: 34px; height: 34px; border-radius: 10px; border: 2px solid #FFFFFF; box-shadow: 0 0 0 1px #D6E3ED; }
.ws-trend-caption { margin: 6px 0 0; color: #70889D; font-size: 10px; }
.ws-q-empty { padding: 16px 10px; color: #6B8298; font-size: 11.5px; line-height: 1.55; text-align: center; }
.ws-status-dot { display: inline-block; width: 7px; height: 7px; margin-right: 5px; border-radius: 50%; background: #14B8A6; }
.ws-modal-card { width: min(430px, calc(100vw - 28px)); max-height: calc(100dvh - 28px); overflow-y: auto; padding: 22px; border-radius: 18px; background: #FFFFFF; color: var(--hr-text); box-shadow: 0 28px 70px rgba(6, 21, 40, 0.3); }
.ws-modal-card h2 { margin: 0 0 7px; color: var(--hr-navy-800); font-family: var(--hr-font-display); font-size: 19px; font-weight: 800; letter-spacing: -0.025em; }
.ws-modal-card p { margin: 0 0 12px; color: #5E768C; font-size: 12px; line-height: 1.6; }
@media (min-width: 1025px) {
  .hr-app.ws-panel-open .map-controls-host { right: 458px; }
  .hr-app.ws-panel-open .map-legend-popup { max-width: calc(100% - 500px); }
}
@media (max-width: 1024px) and (min-width: 761px) {
  .hr-app.ws-panel-open .map-controls-host { right: 18px; }
  .hr-app.ws-panel-open .ws-detail-drawer { width: calc(100% - 36px); max-width: 620px; }
}
@media (max-width: 760px) {
  .ws-rail-host { position: fixed; left: 0; right: 0; bottom: 0; z-index: 1850; width: 100%; height: 64px; min-width: 0; flex: none; }
  .ws-rail { flex-direction: row; align-items: stretch; gap: 3px; width: 100%; height: 64px; padding: 4px 6px; overflow-x: auto; overflow-y: hidden; border-top: 1px solid rgba(255, 255, 255, 0.08); box-shadow: 0 -8px 24px rgba(8, 31, 55, 0.22); scrollbar-width: none; }
  .ws-rail::-webkit-scrollbar { display: none; }
  .ws-tool.q-btn { flex: 0 0 54px; width: 54px !important; min-width: 54px !important; height: 54px !important; min-height: 54px !important; border-radius: 11px !important; }
  .ws-tool.q-btn::after { display: none; }
  .ws-tool.q-btn.ws-active::before { left: 50%; top: auto; bottom: 1px; width: 22px; height: 3px; transform: translateX(-50%); border-radius: 3px 3px 0 0; }
  .ws-rail-spacer { flex: 0 0 2px; min-height: 0; }
  .ws-rail-divider { width: 1px; height: 26px; margin: auto 3px; }
  .ws-panel { position: fixed; left: 0; right: 0; top: auto; bottom: 64px; width: 100%; height: min(72dvh, 620px); border: 0; border-top: 1px solid #D6E3ED; border-radius: 20px 20px 0 0; box-shadow: 0 -24px 55px rgba(8, 31, 55, 0.28); z-index: 1750; }
  .ws-panel::before { content: ""; align-self: center; flex: none; width: 36px; height: 4px; margin-top: 8px; border-radius: 4px; background: #D0DFE9; }
  .ws-panel-header { padding: 10px 14px 11px 18px; }
  .ws-panel-title { font-size: 19px; }
  .ws-panel-body { padding: 13px 15px 20px; }
  .ws-detail-drawer, .hr-app.ws-panel-open .ws-detail-drawer { position: fixed; left: 0; right: 0; bottom: 64px; width: 100%; max-height: 68dvh; border: 0; border-top: 1px solid #D6E3ED; border-radius: 20px 20px 0 0; box-shadow: 0 -22px 52px rgba(8, 31, 55, 0.28); z-index: 1650; }
  .ws-detail-header { padding: 9px 14px 10px 18px; }
  .ws-detail-scroll { padding: 12px 15px 18px; }
  .ws-detail-scroll .context-kpi-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .hr-app.ws-detail-open .map-controls-host { display: none; }
  .hr-app.ws-panel-open .map-controls-host { display: none; }
}
@media (max-width: 420px) {
  .ws-form-grid { grid-template-columns: minmax(0, 1fr); }
  .ws-facility-grid { grid-template-columns: minmax(0, 1fr); }
}
@media (prefers-reduced-motion: reduce) {
  .ws-panel, .ws-detail-drawer, .ws-tool.q-btn { animation: none !important; transition: none !important; }
}
"""

WORKSPACE_JS = r"""
(function () {
  'use strict';
  if (window.HRWorkspace && window.HRWorkspace.__ready) { return; }
  var WS = window.HRWorkspace = { __ready: true };
  function appRoot() { return document.querySelector('.hr-app.map-center'); }
  function mapState() {
    var maps = window.__hrMaps || {};
    var keys = Object.keys(maps);
    for (var i = 0; i < keys.length; i += 1) {
      if (maps[keys[i]] && maps[keys[i]].map) { return maps[keys[i]]; }
    }
    return null;
  }
  function emit(name, payload) {
    if (typeof window.emitEvent === 'function') { window.emitEvent(name, payload || {}); }
  }
  WS.onMapReady = function (key) {
    var state = (window.__hrMaps || {})[key];
    if (!state || !state.map) { return; }
    state.wsOverlays = state.wsOverlays || {};
    state.wsOpacity = state.wsOpacity || {};
    state.instanceId = state.instanceId || ('map-' + L.stamp(state.map));
    if (!state.wsHooked) {
      state.wsHooked = true;
      var publishView = function () {
        var map = state.map;
        var c = map.getCenter();
        var b = map.getBounds();
        emit('hr_map_view_changed', {
          center: [c.lat, c.lng], zoom: map.getZoom(),
          bounds: { south: b.getSouth(), west: b.getWest(), north: b.getNorth(), east: b.getEast() }
        });
      };
      state.map.on('moveend zoomend', publishView);
      window.setTimeout(publishView, 120);
    }
  };
  WS.getState = function () {
    var state = mapState();
    if (!state) { return null; }
    var center = state.map.getCenter();
    var bounds = state.map.getBounds();
    var layers = {};
    Object.keys(state.layers || {}).forEach(function (id) {
      layers[id] = { visible: !!state.map.hasLayer(state.layers[id]), opacity: state.wsOpacity && state.wsOpacity[id] !== undefined ? state.wsOpacity[id] : 1 };
    });
    var overlays = {};
    Object.keys(state.wsOverlays || {}).forEach(function (id) {
      overlays[id] = { visible: !!state.map.hasLayer(state.wsOverlays[id]) };
    });
    return {
      instanceId: state.instanceId || null, center: [center.lat, center.lng], zoom: state.map.getZoom(),
      bounds: { south: bounds.getSouth(), west: bounds.getWest(), north: bounds.getNorth(), east: bounds.getEast() },
      layers: layers, overlays: overlays, size: state.map.getSize()
    };
  };
  WS.setLayerVisible = function (id, visible) {
    var state = mapState();
    if (!state || !state.layers || !state.layers[id]) { return false; }
    if (visible) { if (!state.map.hasLayer(state.layers[id])) { state.layers[id].addTo(state.map); } }
    else if (state.map.hasLayer(state.layers[id])) { state.layers[id].removeFrom ? state.layers[id].removeFrom(state.map) : state.map.removeLayer(state.layers[id]); }
    return true;
  };
  WS.setLayerOpacity = function (id, value) {
    var state = mapState();
    if (!state) { return; }
    state.wsOpacity = state.wsOpacity || {};
    state.wsOpacity[id] = value;
    if (id === 'basemap') {
      var pane = state.map.getPane('tilePane');
      if (pane) { pane.style.opacity = String(value); }
      return;
    }
    var layer = state.layers && state.layers[id];
    if (!layer || typeof layer.eachLayer !== 'function') { return; }
    layer.eachLayer(function (child) {
      if (!child.setStyle) { return; }
      if (!child.__wsBaseStyle) {
        var o = child.options || {};
        child.__wsBaseStyle = { color: o.color, weight: o.weight, fillColor: o.fillColor, fillOpacity: o.fillOpacity, opacity: o.opacity, dashArray: o.dashArray };
      }
      var b = child.__wsBaseStyle;
      child.setStyle({
        color: b.color, weight: b.weight, fillColor: b.fillColor,
        fillOpacity: (b.fillOpacity === undefined ? 1 : b.fillOpacity) * value,
        opacity: (b.opacity === undefined ? 1 : b.opacity) * value,
        dashArray: b.dashArray
      });
    });
  };
  function overlayStyle(props, factor) {
    var o = props || {};
    return { color: '#78350F', weight: 2.5, fillColor: o.color || '#D97706', fillOpacity: 0.9 * factor, opacity: factor, dashArray: '3 2' };
  }
  WS.registerOverlay = function (id, geojson, options) {
    var state = mapState();
    if (!state) { return false; }
    state.wsOverlays = state.wsOverlays || {};
    state.wsOpacity = state.wsOpacity || {};
    if (state.wsOverlays[id]) { state.map.removeLayer(state.wsOverlays[id]); }
    var opts = options || {};
    var factor = state.wsOpacity[id] === undefined ? 1 : state.wsOpacity[id];
    state.wsOpacity[id] = factor;
    var layer = L.geoJSON(geojson, {
      pane: opts.pane || 'hrOptimizationPane',
      pointToLayer: function (feature, latlng) {
        var color = (feature.properties && feature.properties.color) || opts.color || '#D97706';
        return L.circleMarker(latlng, { pane: opts.pane || 'hrOptimizationPane', radius: opts.radius || 10, color: '#78350F', weight: 2.5, fillColor: color, fillOpacity: 0.92 * factor, opacity: factor, dashArray: '3 2' });
      },
      style: function (feature) { return overlayStyle(feature.properties, factor); },
      onEachFeature: function (feature, lyr) {
        if (feature.properties && feature.properties.tooltip) { lyr.bindTooltip(feature.properties.tooltip, { sticky: true }); }
      }
    });
    layer.addTo(state.map);
    state.wsOverlays[id] = layer;
    return true;
  };
  WS.updateOverlay = WS.registerOverlay;
  WS.removeOverlay = function (id) {
    var state = mapState();
    if (!state || !state.wsOverlays || !state.wsOverlays[id]) { return false; }
    state.map.removeLayer(state.wsOverlays[id]);
    delete state.wsOverlays[id];
    return true;
  };
  WS.clearOverlays = function () {
    var state = mapState();
    if (!state) { return; }
    Object.keys(state.wsOverlays || {}).forEach(function (id) { state.map.removeLayer(state.wsOverlays[id]); });
    state.wsOverlays = {};
  };
  WS.setOverlayVisible = function (id, visible) {
    var state = mapState();
    if (!state || !state.wsOverlays || !state.wsOverlays[id]) { return false; }
    if (visible) { if (!state.map.hasLayer(state.wsOverlays[id])) { state.wsOverlays[id].addTo(state.map); } }
    else if (state.map.hasLayer(state.wsOverlays[id])) { state.map.removeLayer(state.wsOverlays[id]); }
    return true;
  };
  WS.zoomToOverlay = function (id) {
    var state = mapState();
    if (!state || !state.wsOverlays || !state.wsOverlays[id]) { return false; }
    var bounds = state.wsOverlays[id].getBounds();
    if (bounds && bounds.isValid()) { state.map.fitBounds(bounds, { padding: [70, 70], maxZoom: 13, animate: true }); }
    return true;
  };
  WS.setOverlayOpacity = function (id, value) {
    var state = mapState();
    if (!state || !state.wsOverlays || !state.wsOverlays[id]) { return; }
    state.wsOpacity = state.wsOpacity || {};
    state.wsOpacity[id] = value;
    state.wsOverlays[id].setStyle(function (feature) { return overlayStyle(feature.properties, value); });
    state.wsOverlays[id].eachLayer(function (child) { if (child.setStyle && child.setRadius) { child.setStyle({ fillOpacity: 0.92 * value, opacity: value }); } });
  };
  WS.setPanelOpen = function (open) {
    var root = appRoot();
    if (!root) { return; }
    root.classList.toggle('ws-panel-open', !!open);
    var panel = document.getElementById('ws-panel');
    if (panel) {
      panel.setAttribute('aria-hidden', open ? 'false' : 'true');
      panel.inert = !open;
    }
  };
  WS.showDetail = function (open) {
    var root = appRoot();
    if (!root) { return; }
    root.classList.toggle('ws-detail-open', !!open);
    var drawer = document.getElementById('ws-detail-drawer');
    if (drawer) {
      drawer.setAttribute('aria-hidden', open ? 'false' : 'true');
      drawer.inert = !open;
    }
  };
  WS.selectArea = function () { emit('hr_feature_selected', { kind: 'area' }); };
  WS.selectFacility = function (index) { emit('hr_feature_selected', { kind: 'facility', index: Number(index) }); };
  WS.selectOverlayFeature = function (layerId, properties) { emit('hr_feature_selected', { kind: 'layer_feature', layerId: layerId, properties: properties || {} }); };
  WS.pushTool = function (tool) {
    var name = tool || 'explore';
    var url = new URL(window.location.href);
    if (name !== 'explore') { url.searchParams.set('tool', name); } else { url.searchParams.delete('tool'); }
    var data = { tool: name };
    if (window.__hrHistoryNavigation) { window.__hrHistoryNavigation = false; window.history.replaceState(data, '', url.toString()); }
    else { window.history.pushState(data, '', url.toString()); }
  };
  WS.openToolFromLink = function (tool) {
    var button = document.querySelector('.ws-tool[data-tool="' + tool + '"]');
    if (button) { button.click(); }
  };
  WS.openCondition = function (tool, conditionId) {
    emit('hr_open_indicator', { tool: tool || 'burden', conditionId: conditionId || '' });
  };
  window.addEventListener('popstate', function (event) {
    var tool = (event.state && event.state.tool) || new URL(window.location.href).searchParams.get('tool') || 'explore';
    var button = document.querySelector('.ws-tool[data-tool="' + tool + '"]') || document.querySelector('.ws-tool[data-tool="explore"]');
    if (button) { window.__hrHistoryNavigation = true; button.click(); }
  });
  document.addEventListener('keydown', function (event) {
    if (event.key !== 'Escape') { return; }
    var root = appRoot();
    if (!root) { return; }
    if (root.classList.contains('ws-detail-open')) {
      var detailClose = document.querySelector('[aria-label="Close feature details"]');
      if (detailClose) { detailClose.click(); return; }
    }
    if (root.classList.contains('ws-panel-open')) {
      var panelClose = root.querySelector('.ws-panel-close');
      if (panelClose) { panelClose.click(); }
    }
  });
  document.addEventListener('click', function (event) {
    var target = event.target instanceof Element ? event.target.closest('[data-ws-tool]') : null;
    if (target) { event.preventDefault(); WS.openToolFromLink(target.getAttribute('data-ws-tool')); }
  });
  function init() {
    var root = appRoot();
    if (!root) { return; }
    WS.onMapReady(Object.keys(window.__hrMaps || {})[0]);
    var initial = root.getAttribute('data-active-tool') || 'explore';
    window.history.replaceState({ tool: initial }, '', window.location.href);
    WS.setPanelOpen(root.classList.contains('ws-panel-open'));
    WS.showDetail(root.classList.contains('ws-detail-open'));
  }
  if (document.readyState === 'loading') { document.addEventListener('DOMContentLoaded', init); }
  else { window.setTimeout(init, 0); }
})();
"""
