# ruff: noqa: E501
"""Design-system layer for the map-first HealthReach experience.

The application already has detailed, domain-specific workspaces. This module
adds the new brand tokens, landing-page styling, map-workspace chrome, and
progressive client interactions on top of those existing components.
"""

from __future__ import annotations

EXPERIENCE_CSS = r"""
/* ==========================================================================
   HealthReach AI · Atlas design system (2026)
   Navy foundations, sea-glass accents, warm white surfaces, calm motion.
   ========================================================================== */
:root {
  --hr-ink: #0B1F3A;
  --hr-navy-950: #061528;
  --hr-navy-900: #081D35;
  --hr-navy-800: #0B2545;
  --hr-navy-700: #123B5A;
  --hr-sea: #0D9488;
  --hr-sea-deep: #0F6E72;
  --hr-aqua: #2DD4BF;
  --hr-aqua-light: #7DE8DD;
  --hr-sky: #0EA5E9;
  --hr-mist: #F3F7FB;
  --hr-cloud: #E9F1F7;
  --hr-line: #DCE6EF;
  --hr-line-soft: #EAF0F5;
  --hr-body: #52677E;
  --hr-primary: #0F6E8C;
  --hr-primary-hover: #0B5872;
  --hr-deep-teal: #0B2545;
  --hr-background: #F3F7FB;
  --hr-surface: #FFFFFF;
  --hr-surface-muted: #F5F8FB;
  --hr-text: #10233B;
  --hr-text-muted: #52677E;
  --hr-secondary: #5B6E84;
  --hr-border: #DCE6EF;
  --hr-success: #0F8A65;
  --hr-warning: #C77700;
  --hr-warning-text: #8A4B00;
  --hr-danger: #BF3B33;
  --hr-info: #0B6E8C;
  --hr-radius-sm: 9px;
  --hr-radius-md: 14px;
  --hr-font-body: "Inter", "Segoe UI", system-ui, -apple-system, sans-serif;
  --hr-font-display: "Manrope", "Inter", "Segoe UI", system-ui, sans-serif;
  --hr-shadow-soft: 0 8px 28px rgba(11, 37, 69, 0.06);
  --hr-shadow-float: 0 20px 55px rgba(8, 31, 55, 0.18);
}
html { scroll-behavior: smooth; scroll-padding-top: 88px; }
body, .q-page { font-family: var(--hr-font-body); color: var(--hr-text); background: var(--hr-mist); }
h1, h2, h3, .hero-title, .lp-section h2, .page-title, .hmap-kpi-value,
.mini-score-row strong, .map-float-card strong, .score-ring strong {
  font-family: var(--hr-font-display);
}
.material-icons { font-feature-settings: "liga"; }
[hidden] { display: none !important; }
::selection { background: #B7F1E9; color: #06233B; }

/* ---------- Brand lockup ---------- */
.brand-lockup { display: inline-flex; align-items: center; gap: 10px; text-decoration: none; white-space: nowrap; }
.brand-mark-svg { width: 34px; height: 34px; display: flex; align-items: center; flex: none; }
.brand-mark-svg svg { display: block; width: 100%; height: 100%; }
.brand-wordmark { display: inline-flex; align-items: baseline; gap: 5px; }
.brand-name { font-family: var(--hr-font-display); font-size: 19px; font-weight: 800; letter-spacing: -0.035em; line-height: 1; color: var(--hr-navy-800); }
.brand-ai { font-size: 10px; font-weight: 800; letter-spacing: 0.06em; color: #0B6768; background: #D9F6F1; border-radius: 5px; padding: 2px 5px; line-height: 1.25; }

/* ---------- Quasar controls ---------- */
.q-field--outlined .q-field__control { border-radius: 10px; background: #FFFFFF; }
.q-field--outlined .q-field__control:before { border-color: #CDDCE7; }
.q-field--dense .q-field__control, .q-field--dense .q-field__marginal { min-height: 40px; height: 40px; }
.q-field__native, .q-field__input, .q-field__prefix, .q-field__suffix { color: var(--hr-text); }
.q-field__label { color: var(--hr-secondary); }
.q-btn { letter-spacing: 0; font-weight: 600; text-transform: none; }
.q-btn:not(.q-btn--round):not(.q-btn--fab) { border-radius: 10px; }
.q-menu { border-radius: 12px !important; box-shadow: var(--hr-shadow-float) !important; }
.q-notification { font-family: var(--hr-font-body); border-radius: 12px !important; box-shadow: var(--hr-shadow-float) !important; }

/* ---------- Public shell ---------- */
.public-header-v2 {
  position: sticky; top: 0; z-index: 2000; min-height: 74px;
  background: rgba(6, 21, 40, 0.96); border-bottom: 1px solid rgba(148, 197, 217, 0.13);
}
.public-header-v2 .public-header-inner { width: min(1240px, calc(100% - 48px)); min-height: 74px; display: flex; align-items: center; justify-content: space-between; gap: 24px; }
.public-header-v2 .brand-name { color: #FFFFFF; }
.public-header-v2 .brand-ai { color: #7DE8DD; background: rgba(45, 212, 191, 0.14); }
.public-header-v2 .public-nav { display: flex; align-items: center; gap: 26px; }
.public-header-v2 .public-nav-link { color: #B8CADB; font-size: 13px; font-weight: 550; text-decoration: none; transition: color 140ms ease; }
.public-header-v2 .public-nav-link:hover { color: #FFFFFF; }
.public-header-v2 .action-link.action-primary {
  min-height: 38px; padding: 0 18px; border-radius: 10px; color: #052033; font-weight: 750;
  background: linear-gradient(135deg, #5EEAD4, #2DD4BF); box-shadow: 0 8px 22px rgba(45, 212, 191, 0.18);
}
.public-header-v2 .action-link.action-primary:hover { color: #052033; background: #7DE8DD; transform: translateY(-1px); }
.public-footer-v2 { background: var(--hr-navy-950); color: #9EB5C9; padding: 36px 0 24px; border: 0; }
.public-footer-v2 .public-footer-inner { width: min(1240px, calc(100% - 48px)); display: grid; grid-template-columns: minmax(0, 1fr) auto; align-items: center; gap: 18px 32px; min-height: 0; font-size: 12.5px; }
.public-footer-v2 .brand-name { color: #FFFFFF; }
.footer-tagline { color: #8FAAC2; font-size: 12px; margin-top: 8px; }
.footer-links { display: flex; align-items: center; gap: 24px; flex-wrap: wrap; }
.footer-link { color: #B8CADB; text-decoration: none; font-size: 12.5px; font-weight: 550; }
.footer-link:hover { color: #FFFFFF; }
.footer-copyright { grid-column: 1 / -1; padding-top: 18px; border-top: 1px solid rgba(255, 255, 255, 0.08); color: #7894AB; font-size: 11.5px; }

/* ==========================================================================
   Landing page
   ========================================================================== */
.landing-v2 { background: #FFFFFF; color: var(--hr-text); overflow: hidden; }
.lp-block { display: block; width: 100%; }
.lp-section { padding: 108px 0; background: #FFFFFF; position: relative; }
.lp-section-inner { width: min(1240px, calc(100% - 48px)); margin: 0 auto; }
.lp-section-heading { max-width: 730px; margin-bottom: 48px; }
.lp-section-heading.lp-centered { text-align: center; margin-left: auto; margin-right: auto; }
.lp-kicker { display: inline-flex; align-items: center; gap: 8px; color: #0F766E; font-size: 11.5px; font-weight: 800; letter-spacing: 0.13em; text-transform: uppercase; }
.lp-kicker-light { color: #5EEAD4; }
.lp-section h2 { margin: 14px 0 0; color: var(--hr-navy-800); font-size: clamp(32px, 3.6vw, 48px); line-height: 1.1; font-weight: 750; letter-spacing: -0.035em; }
.lp-section-heading > p { margin: 18px 0 0; color: var(--hr-body); font-size: 16.5px; line-height: 1.7; max-width: 670px; }
.lp-section-heading.lp-centered > p { margin-left: auto; margin-right: auto; }

/* Hero */
.hero-v2 { position: relative; overflow: hidden; padding: 78px 0 90px; background: var(--hr-navy-950); color: #FFFFFF; }
.hero-v2::before {
  content: ""; position: absolute; inset: 0; pointer-events: none; opacity: 0.5;
  background-image: linear-gradient(rgba(125, 211, 252, 0.055) 1px, transparent 1px), linear-gradient(90deg, rgba(125, 211, 252, 0.055) 1px, transparent 1px);
  background-size: 56px 56px; mask-image: linear-gradient(180deg, rgba(0, 0, 0, 0.85), transparent 85%);
}
.hero-aurora { position: absolute; border-radius: 50%; pointer-events: none; filter: blur(12px); }
.hero-aurora-one { width: 760px; height: 760px; right: -170px; top: -310px; background: radial-gradient(circle, rgba(45, 212, 191, 0.23), transparent 66%); }
.hero-aurora-two { width: 640px; height: 640px; left: -240px; bottom: -390px; background: radial-gradient(circle, rgba(14, 165, 233, 0.21), transparent 68%); }
.hero-grid { position: relative; z-index: 1; width: min(1240px, calc(100% - 48px)); margin: 0 auto; display: grid; grid-template-columns: minmax(0, 1.06fr) minmax(0, 0.94fr); align-items: center; gap: clamp(36px, 5vw, 76px); }
.hero-copy { min-width: 0; }
.hero-eyebrow { display: inline-flex; align-items: center; gap: 9px; border: 1px solid rgba(94, 234, 212, 0.22); background: rgba(45, 212, 191, 0.08); color: #8EEEE4; padding: 7px 12px; border-radius: 999px; font-size: 11px; font-weight: 700; letter-spacing: 0.085em; text-transform: uppercase; }
.eyebrow-dot { width: 6px; height: 6px; border-radius: 50%; background: #5EEAD4; box-shadow: 0 0 0 4px rgba(94, 234, 212, 0.13); animation: hrBreathe 2.8s ease-in-out infinite; }
.hero-title { margin: 25px 0 0; color: #FFFFFF; font-size: clamp(42px, 4.9vw, 70px); font-weight: 750; line-height: 1.035; letter-spacing: -0.048em; text-wrap: balance; }
.hero-title span { display: block; margin-top: 6px; color: transparent; background: linear-gradient(100deg, #7DE8DD 5%, #5EEAD4 45%, #7DD3FC 100%); -webkit-background-clip: text; background-clip: text; }
.hero-lede { margin: 24px 0 0; max-width: 590px; color: #B8CADB; font-size: 17.5px; line-height: 1.68; }
.hero-actions { display: flex; flex-wrap: wrap; align-items: center; gap: 12px; margin-top: 32px; }
.hero-btn { display: inline-flex; align-items: center; justify-content: center; gap: 8px; min-height: 50px; padding: 0 22px; border-radius: 12px; font-size: 14px; font-weight: 700; text-decoration: none; transition: transform 150ms ease, background 150ms ease, border-color 150ms ease, box-shadow 150ms ease; }
.hero-btn .material-icons { font-size: 19px; transition: transform 150ms ease; }
.hero-btn:hover .material-icons { transform: translateX(3px); }
.hero-btn-primary { color: #042235; background: linear-gradient(135deg, #5EEAD4, #2DD4BF); box-shadow: 0 12px 32px rgba(45, 212, 191, 0.22); }
.hero-btn-primary:hover { color: #042235; background: #7DE8DD; transform: translateY(-2px); box-shadow: 0 16px 38px rgba(45, 212, 191, 0.28); }
.hero-btn-ghost { color: #EAF5FB; border: 1px solid rgba(203, 225, 240, 0.25); background: rgba(255, 255, 255, 0.035); }
.hero-btn-ghost:hover { color: #FFFFFF; border-color: rgba(125, 232, 221, 0.55); background: rgba(125, 232, 221, 0.08); transform: translateY(-2px); }
.hero-trust { display: flex; align-items: center; gap: 8px; margin: 22px 0 0; color: #93AEC4; font-size: 12px; }
.hero-trust .material-icons { font-size: 16px; color: #5EEAD4; }
.hero-readiness { margin-top: 34px; padding-top: 22px; border-top: 1px solid rgba(167, 198, 219, 0.14); max-width: 640px; }
.hero-readiness-label { display: block; color: #7DE8DD; font-size: 10.5px; font-weight: 800; letter-spacing: 0.12em; text-transform: uppercase; }
.hero-readiness-summary { margin: 7px 0 0; color: #D5E3EE; font-size: 12.5px; }
.hero-readiness-areas { display: flex; flex-wrap: wrap; gap: 8px 10px; list-style: none; padding: 0; margin: 11px 0 0; }
.hero-readiness-areas li { display: inline-flex; align-items: center; gap: 7px; padding: 6px 10px; border-radius: 8px; border: 1px solid rgba(160, 196, 218, 0.16); background: rgba(255, 255, 255, 0.035); color: #B8CADB; font-size: 11px; }
.status-pulse { width: 5px; height: 5px; border-radius: 50%; background: #5EEAD4; }

.hero-visual { min-width: 0; position: relative; perspective: 1400px; }
.hero-map-card { position: relative; border-radius: 28px; padding: 22px 22px 18px; background: linear-gradient(158deg, #0C2B47 0%, #081E36 60%, #07192D 100%); border: 1px solid rgba(125, 211, 252, 0.19); box-shadow: 0 42px 90px rgba(0, 0, 0, 0.36), inset 0 1px 0 rgba(255, 255, 255, 0.08); animation: hrLift 800ms cubic-bezier(0.2, 0.75, 0.2, 1) both; }
.hero-map-card::before { content: ""; position: absolute; inset: 1px; border-radius: 27px; pointer-events: none; background: linear-gradient(140deg, rgba(94, 234, 212, 0.08), transparent 32%); }
.hero-map-top { position: relative; display: flex; align-items: center; justify-content: space-between; gap: 12px; }
.hero-map-place { display: inline-flex; align-items: center; gap: 9px; color: #F2FAFF; font-size: 13px; font-weight: 650; letter-spacing: -0.01em; }
.hero-map-pin { width: 8px; height: 8px; border-radius: 50%; background: #5EEAD4; box-shadow: 0 0 0 4px rgba(94, 234, 212, 0.14); }
.hero-pilot-chip { display: inline-flex; align-items: center; padding: 5px 9px; border-radius: 7px; color: #8EEEE4; background: rgba(45, 212, 191, 0.11); border: 1px solid rgba(94, 234, 212, 0.18); font-size: 10px; font-weight: 700; letter-spacing: 0.035em; white-space: nowrap; }
.hero-map-svg { display: block; width: 100%; height: auto; margin-top: 6px; overflow: visible; position: relative; }
.hr-map-boundary { filter: drop-shadow(0 0 9px rgba(45, 212, 191, 0.38)); stroke-dasharray: 1600; stroke-dashoffset: 1600; animation: hrDrawBoundary 2.1s 180ms cubic-bezier(0.4, 0, 0.2, 1) forwards; }
.hr-map-dot { stroke: #FFFFFF; stroke-width: 1.25; filter: drop-shadow(0 0 4px rgba(45, 212, 191, 0.6)); transform-box: fill-box; transform-origin: center; animation: hrMarker 4.2s ease-in-out infinite; }
.hr-map-dot:nth-child(3n) { animation-delay: -1.4s; }
.hr-map-dot:nth-child(4n+1) { animation-delay: -2.7s; }
.hero-map-svg-compact .hr-map-dot { animation: none; }
.map-float-card { position: absolute; z-index: 2; min-width: 168px; padding: 13px 15px 12px; border-radius: 14px; background: #F9FCFF; color: var(--hr-navy-800); box-shadow: 0 18px 44px rgba(0, 8, 20, 0.38), 0 0 0 1px rgba(220, 234, 244, 0.9); display: flex; flex-direction: column; }
.map-float-card span { color: #587086; font-size: 10px; font-weight: 750; letter-spacing: 0.055em; text-transform: uppercase; }
.map-float-card strong { margin-top: 4px; font-size: 25px; font-weight: 800; letter-spacing: -0.035em; line-height: 1.1; color: var(--hr-navy-800); font-variant-numeric: tabular-nums; }
.map-float-card small { margin-top: 3px; color: #6B8298; font-size: 10px; }
.map-float-population { top: 92px; left: -28px; }
.map-float-coverage { right: -22px; bottom: 88px; }
.hero-map-bottom { position: relative; display: flex; flex-wrap: wrap; align-items: center; gap: 10px 18px; margin-top: 2px; color: #A8C0D4; font-size: 10.5px; }
.hero-map-bottom span { display: inline-flex; align-items: center; gap: 6px; }
.legend-dot { width: 7px; height: 7px; border-radius: 50%; display: inline-block; }
.legend-dot-teal { background: #2DD4BF; }
.legend-dot-line { width: 12px; height: 2px; border-radius: 2px; background: #7DD3FC; }
.hero-map-fallback { padding-bottom: 34px; text-align: center; }
.hero-map-empty-visual { margin: 46px auto 16px; width: 102px; height: 102px; border-radius: 30px; display: grid; place-items: center; background: rgba(45, 212, 191, 0.1); color: #5EEAD4; border: 1px solid rgba(94, 234, 212, 0.2); }
.hero-map-empty-visual .material-icons { font-size: 46px; }
.hero-map-empty-copy { max-width: 320px; margin: 0 auto 28px; color: #B8CADB; font-size: 13px; line-height: 1.65; }

/* Interactive preview */
.lp-preview-section { background: linear-gradient(180deg, #F3F8FC 0%, #FFFFFF 100%); }
.preview-tabs { width: fit-content; margin: 0 auto 24px; display: flex; gap: 4px; padding: 5px; border-radius: 14px; background: #E5EEF5; }
.preview-tab { appearance: none; border: 0; background: transparent; display: inline-flex; align-items: center; gap: 7px; padding: 11px 18px; border-radius: 10px; color: #52677E; font: 600 13px var(--hr-font-body); cursor: pointer; transition: background 140ms ease, color 140ms ease, box-shadow 140ms ease; }
.preview-tab .material-icons { font-size: 18px; }
.preview-tab:hover { color: var(--hr-navy-800); }
.preview-tab.is-active { background: #FFFFFF; color: var(--hr-navy-800); box-shadow: 0 3px 10px rgba(11, 37, 69, 0.11); }
.preview-frame { border: 1px solid #D4E1EB; border-radius: 22px; overflow: hidden; background: #FFFFFF; box-shadow: 0 32px 76px rgba(11, 37, 69, 0.14), 0 2px 5px rgba(11, 37, 69, 0.05); }
.preview-browser { position: relative; height: 46px; display: flex; align-items: center; justify-content: center; border-bottom: 1px solid #DBE6EF; background: #F1F6FA; }
.browser-dots { position: absolute; left: 20px; display: flex; gap: 6px; }
.browser-dots i { width: 8px; height: 8px; border-radius: 50%; background: #C4D4E0; }
.browser-dots i:first-child { background: #F3A8A0; }
.browser-dots i:nth-child(2) { background: #F4CF8C; }
.browser-dots i:nth-child(3) { background: #91D9BF; }
.browser-address { display: inline-flex; align-items: center; gap: 6px; padding: 5px 15px; border-radius: 7px; background: #FFFFFF; border: 1px solid #DFE9F1; color: #657D93; font-size: 10.5px; }
.browser-address .material-icons { font-size: 12px; color: #0F8A65; }
.preview-app { display: grid; grid-template-columns: 62px minmax(0, 1fr); min-height: 520px; background: #EDF4F9; }
.preview-rail { display: flex; flex-direction: column; align-items: center; gap: 9px; padding: 20px 0; background: var(--hr-navy-800); color: #7694AF; }
.preview-rail span { display: grid; place-items: center; width: 38px; height: 38px; border-radius: 10px; font-size: 20px; }
.preview-rail span.active { color: #7DE8DD; background: rgba(45, 212, 191, 0.15); }
.preview-stage { min-width: 0; padding: 20px 22px 24px; }
.preview-search { display: flex; align-items: center; gap: 9px; width: min(430px, 100%); height: 40px; margin: 0 auto 18px; padding: 0 13px; border-radius: 11px; background: #FFFFFF; border: 1px solid #D7E4EE; color: #70879B; font-size: 12px; box-shadow: 0 3px 10px rgba(11, 37, 69, 0.04); }
.preview-search .material-icons { font-size: 18px; color: #0F6E8C; }
.preview-panel { display: none; }
.preview-panel.is-active { display: grid; grid-template-columns: 215px minmax(0, 1fr); gap: 16px; animation: hrPanelIn 220ms ease-out; }
.mini-drawer, .mini-priority, .mini-evidence, .mini-chat { background: #FFFFFF; border: 1px solid #DBE7F0; border-radius: 16px; padding: 19px; box-shadow: 0 6px 20px rgba(11, 37, 69, 0.045); align-self: start; }
.mini-drawer-title { display: block; margin-bottom: 6px; font-family: var(--hr-font-display); font-size: 13px; font-weight: 750; color: var(--hr-navy-800); }
.mini-layer { display: flex; align-items: center; gap: 8px; padding: 10px 0; border-bottom: 1px solid #EDF2F6; color: #28445F; font-size: 11.5px; font-weight: 550; line-height: 1.3; }
.mini-layer:last-child { border-bottom: 0; }
.mini-layer small { margin-left: auto; color: #0F7A65; font-size: 9.5px; white-space: nowrap; }
.mini-check { width: 16px; height: 16px; border-radius: 5px; display: grid; place-items: center; flex: none; background: #0D9488; color: #FFFFFF; font-size: 10px; font-weight: 800; }
.mini-map { position: relative; min-height: 360px; display: flex; align-items: center; justify-content: center; overflow: hidden; border-radius: 16px; border: 1px solid rgba(125, 211, 252, 0.16); background: linear-gradient(158deg, #0D2B46, #081D35); }
.mini-map .hero-map-svg { margin: 0; padding: 8px 8px 24px; }
.mini-map-caption { position: absolute; left: 15px; bottom: 13px; display: inline-flex; align-items: center; gap: 6px; color: #A8C0D4; font-size: 10px; }
.mini-map-caption i { width: 6px; height: 6px; border-radius: 50%; background: #5EEAD4; }
.preview-panel[data-preview-panel="priorities"] { grid-template-columns: minmax(0, 1.08fr) minmax(0, 0.92fr); }
.preview-panel[data-preview-panel="ask"] { grid-template-columns: minmax(0, 1fr); }
.mini-eyebrow { display: block; color: #5B7288; font-size: 10px; font-weight: 800; letter-spacing: 0.085em; text-transform: uppercase; }
.mini-spaced { margin-top: 22px; }
.mini-score-row { display: flex; align-items: flex-end; justify-content: space-between; gap: 14px; margin-top: 9px; }
.mini-score-row strong { color: var(--hr-navy-800); font-size: 50px; line-height: 1; font-weight: 800; letter-spacing: -0.045em; font-variant-numeric: tabular-nums; }
.mini-score-row strong small { margin-left: 4px; color: #748BA0; font-family: var(--hr-font-body); font-size: 12px; font-weight: 600; letter-spacing: 0; }
.mini-status { display: inline-flex; padding: 5px 9px; border-radius: 7px; color: #8A4B00; background: #FFF3D6; border: 1px solid #F6DFAD; font-size: 10.5px; font-weight: 700; white-space: nowrap; }
.mini-note { margin: 14px 0 16px; padding: 11px 12px; border-radius: 10px; background: #F5F9FC; color: #5E7389; font-size: 11.5px; line-height: 1.6; }
.mini-dims { display: grid; gap: 1px; }
.mini-dim { display: grid; grid-template-columns: minmax(0, 1fr) 38px; gap: 7px 10px; align-items: center; padding: 10px 0; border-bottom: 1px solid #EDF2F6; }
.mini-dim > div:first-child { display: flex; align-items: center; justify-content: space-between; gap: 8px; grid-column: 1 / -1; }
.mini-dim span { color: #263F59; font-size: 12px; font-weight: 600; }
.mini-dim small { color: #748BA0; font-size: 10px; }
.mini-track { height: 6px; border-radius: 99px; overflow: hidden; background: #E8F0F5; }
.mini-track i { display: block; height: 100%; border-radius: inherit; background: linear-gradient(90deg, #0F766E, #2DD4BF); }
.mini-dim b { grid-column: 2; grid-row: 2; color: #203B56; font-size: 11.5px; font-weight: 750; text-align: right; font-variant-numeric: tabular-nums; }
.mini-missing { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; margin-top: 13px; }
.mini-missing > span:first-child { margin-right: 4px; color: #647B91; font-size: 10.5px; font-weight: 600; }
.mini-missing > span:not(:first-child) { padding: 4px 8px; border-radius: 6px; background: #FFF0ED; color: #A2402E; border: 1px solid #F7D1C8; font-size: 10.5px; font-weight: 650; }
.mini-evidence h3, .mini-chat h3 { margin: 11px 0 12px; font-family: var(--hr-font-display); font-size: 25px; line-height: 1.18; letter-spacing: -0.03em; color: var(--hr-navy-800); }
.mini-sensitivity, .mini-observations { display: grid; gap: 0; margin: 12px 0 0; padding: 0; list-style: none; }
.mini-sensitivity li, .mini-observations li { display: flex; align-items: center; gap: 10px; padding: 10px 0; border-bottom: 1px solid #EDF2F6; font-size: 11.5px; }
.mini-sensitivity li span, .mini-observations li span { color: #526B82; flex: 1; }
.mini-sensitivity li strong { color: var(--hr-navy-800); font-size: 12px; font-variant-numeric: tabular-nums; }
.mini-observations li strong { color: #173A55; font-weight: 650; text-align: right; }
.mini-observations li small { color: #7A90A4; font-size: 10px; min-width: 28px; text-align: right; }
.mini-empty { color: #748BA0 !important; }
.mini-footnote { margin: 14px 0 0; color: #6B8298; font-size: 10.5px; line-height: 1.6; }
.mini-prompt-list { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 9px; margin-top: 18px; }
.mini-prompt { padding: 11px 13px; border: 1px solid #DBE7F0; border-radius: 10px; background: #F8FBFD; color: #294761; font-size: 12px; line-height: 1.45; }
.mini-assistant-note { display: flex; align-items: flex-start; gap: 12px; margin-top: 18px; padding: 15px; border-radius: 13px; border: 1px solid #C5EBE3; background: #EDFAF7; }
.mini-assistant-note > .material-icons { font-size: 22px; color: #0F766E; }
.mini-assistant-note strong { display: block; color: #154E4D; font-size: 12px; }
.mini-assistant-note p { margin: 5px 0 0; color: #436E70; font-size: 11.5px; line-height: 1.6; }
.preview-cta-row { display: flex; flex-wrap: wrap; align-items: center; justify-content: center; gap: 8px 20px; margin-top: 24px; color: #6B8298; font-size: 12px; }
.lp-text-cta { display: inline-flex; align-items: center; gap: 4px; color: #0B667C; font-size: 13px; font-weight: 750; text-decoration: none; }
.lp-text-cta .material-icons { font-size: 18px; transition: transform 150ms ease; }
.lp-text-cta:hover .material-icons { transform: translateX(3px); }
.lp-text-cta-light { color: #7DE8DD; }

/* Capabilities */
.lp-capabilities { background: #FFFFFF; }
.capability-grid-v2 { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 30px; }
.capability { padding-top: 24px; border-top: 1px solid #D6E3ED; }
.capability-top { display: flex; align-items: center; justify-content: space-between; }
.capability-number { color: #8196A9; font-size: 11px; font-weight: 750; letter-spacing: 0.08em; }
.capability-icon { display: grid; place-items: center; width: 44px; height: 44px; border-radius: 12px; color: #0F766E; background: #E4F7F3; font-size: 23px; }
.capability h3 { margin: 21px 0 11px; color: var(--hr-navy-800); font-size: 19px; font-weight: 750; line-height: 1.25; letter-spacing: -0.025em; }
.capability p { margin: 0; color: #5A7086; font-size: 13.5px; line-height: 1.72; }
.capability-tags { display: block; margin-top: 18px; color: #0F766E; font-size: 9.5px; font-weight: 750; letter-spacing: 0.06em; text-transform: uppercase; }
.lp-disclaimer { display: flex; align-items: flex-start; gap: 10px; margin: 46px 0 0; padding: 16px 19px; background: #F4F9FC; border-left: 3px solid #2DD4BF; border-radius: 0 10px 10px 0; color: #5B7288; font-size: 12.5px; line-height: 1.65; }
.lp-disclaimer .material-icons { font-size: 18px; color: #0F766E; margin-top: 1px; }

/* How it works */
.lp-how { background: #F4F8FB; }
.how-grid { position: relative; display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 24px; margin: 0; padding: 0; list-style: none; }
.how-grid::before { content: ""; position: absolute; top: 19px; left: 40px; right: 14%; height: 1px; background: linear-gradient(90deg, #B6DCD9, #D9E6EE); }
.how-step { position: relative; z-index: 1; display: flex; align-items: flex-start; gap: 15px; }
.how-index { flex: none; width: 38px; height: 38px; display: grid; place-items: center; border-radius: 50%; background: var(--hr-navy-800); color: #7DE8DD; font-family: var(--hr-font-display); font-size: 12px; font-weight: 800; box-shadow: 0 0 0 6px #F4F8FB; }
.how-verb { display: block; color: #0F766E; font-size: 10px; font-weight: 800; letter-spacing: 0.11em; text-transform: uppercase; }
.how-step h3 { margin: 7px 0 9px; color: var(--hr-navy-800); font-size: 18px; font-weight: 750; line-height: 1.28; letter-spacing: -0.025em; }
.how-step p { margin: 0; color: #5B7288; font-size: 13px; line-height: 1.67; }
.how-cta { margin-top: 42px; text-align: center; }

/* International vision */
.lp-vision { padding: 104px 0; color: #FFFFFF; background: radial-gradient(circle at 88% 16%, rgba(45, 212, 191, 0.17), transparent 31%), radial-gradient(circle at 6% 90%, rgba(14, 165, 233, 0.14), transparent 27%), #071B31; overflow: hidden; position: relative; }
.lp-vision::after { content: ""; position: absolute; inset: 0; pointer-events: none; opacity: 0.45; background-image: radial-gradient(rgba(125, 211, 252, 0.25) 0.8px, transparent 0.8px); background-size: 24px 24px; mask-image: linear-gradient(90deg, transparent, #000 45%, #000 80%, transparent); }
.lp-vision-grid { position: relative; z-index: 1; display: grid; grid-template-columns: minmax(0, 0.95fr) minmax(0, 1.05fr); align-items: center; gap: clamp(40px, 7vw, 96px); }
.lp-vision h2 { margin: 15px 0 21px; color: #FFFFFF; font-size: clamp(34px, 4.1vw, 52px); line-height: 1.07; font-weight: 750; letter-spacing: -0.04em; }
.lp-vision p { max-width: 540px; margin: 0 0 26px; color: #B5C9DB; font-size: 16px; line-height: 1.75; }
.vision-item { display: flex; align-items: flex-start; gap: 18px; padding: 22px 0; border-top: 1px solid rgba(170, 205, 226, 0.15); }
.vision-item:last-child { border-bottom: 1px solid rgba(170, 205, 226, 0.15); }
.vision-item > .material-icons { flex: none; margin-top: 2px; color: #5EEAD4; font-size: 25px; }
.vision-item h3 { margin: 0 0 7px; color: #F0F8FD; font-size: 16px; font-weight: 650; letter-spacing: -0.012em; }
.vision-item p { margin: 0; color: #9FB7CB; font-size: 13px; line-height: 1.68; }

/* Trust */
.lp-trust { background: #FFFFFF; }
.trust-grid { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 34px; }
.trust-pillar { padding-left: 22px; border-left: 1px solid #D8E4ED; }
.trust-icon { display: grid; place-items: center; width: 42px; height: 42px; border-radius: 11px; color: #0F766E; background: #E7F7F4; font-size: 22px; }
.trust-pillar h3 { margin: 18px 0 10px; color: var(--hr-navy-800); font-size: 17px; font-weight: 750; letter-spacing: -0.02em; }
.trust-pillar p { margin: 0; color: #5B7288; font-size: 13px; line-height: 1.72; }

/* Final call to action */
.lp-final { padding: 18px 24px 94px; background: #FFFFFF; }
.lp-final-inner { position: relative; overflow: hidden; width: min(1240px, 100%); margin: 0 auto; padding: 72px 48px; text-align: center; border-radius: 28px; color: #FFFFFF; background: radial-gradient(circle at 82% 12%, rgba(45, 212, 191, 0.26), transparent 32%), radial-gradient(circle at 14% 100%, rgba(14, 165, 233, 0.2), transparent 38%), linear-gradient(135deg, #0A223D, #0C3851); box-shadow: 0 30px 70px rgba(11, 37, 69, 0.2); }
.lp-final-inner h2 { margin: 15px auto 15px; max-width: 760px; color: #FFFFFF; font-size: clamp(32px, 4vw, 48px); line-height: 1.1; font-weight: 750; letter-spacing: -0.04em; }
.lp-final-inner p { max-width: 580px; margin: 0 auto; color: #BED0E0; font-size: 16px; line-height: 1.7; }
.lp-final-actions { justify-content: center; margin-top: 31px; }

/* Auth & account surfaces */
.auth-v2 { position: relative; min-height: 100vh; display: grid; grid-template-columns: minmax(0, 1.04fr) minmax(420px, 0.96fr); background: #FFFFFF; overflow: hidden; }
.auth-visual { position: relative; display: flex; flex-direction: column; justify-content: space-between; padding: 42px 48px; color: #FFFFFF; background: radial-gradient(circle at 78% 26%, rgba(45, 212, 191, 0.28), transparent 34%), radial-gradient(circle at 10% 88%, rgba(14, 165, 233, 0.22), transparent 32%), var(--hr-navy-950); overflow: hidden; }
.auth-visual::before { content: ""; position: absolute; inset: 0; background-image: linear-gradient(rgba(125, 211, 252, 0.06) 1px, transparent 1px), linear-gradient(90deg, rgba(125, 211, 252, 0.06) 1px, transparent 1px); background-size: 52px 52px; mask-image: linear-gradient(180deg, #000, transparent 92%); pointer-events: none; }
.auth-visual .brand-lockup { position: relative; z-index: 2; color: #FFFFFF; }
.auth-visual .brand-name { color: #FFFFFF; }
.auth-visual .brand-ai { color: #7DE8DD; background: rgba(45, 212, 191, 0.14); }
.auth-visual-copy { position: relative; z-index: 2; margin: auto 0; padding: 48px 0; max-width: 540px; }
.auth-visual-copy .eyebrow { display: inline-flex; align-items: center; gap: 8px; color: #7DE8DD; font-size: 10.5px; font-weight: 800; letter-spacing: 0.12em; text-transform: uppercase; }
.auth-visual-copy h1 { margin: 19px 0 18px; color: #FFFFFF; font-family: var(--hr-font-display); font-size: clamp(38px, 4.1vw, 58px); line-height: 1.06; letter-spacing: -0.045em; font-weight: 750; }
.auth-visual-copy p { margin: 0; color: #B8CADB; font-size: 16px; line-height: 1.7; max-width: 470px; }
.auth-signal-art { width: min(100%, 480px); height: 190px; margin-top: 38px; opacity: 0.98; }
.auth-trust-row { position: relative; z-index: 2; display: flex; flex-wrap: wrap; align-items: center; gap: 10px 22px; color: #91AEC5; font-size: 11.5px; }
.auth-trust-row span { display: inline-flex; align-items: center; gap: 6px; }
.auth-trust-row .material-icons { font-size: 16px; color: #5EEAD4; }
.auth-panel { display: grid; place-items: center; padding: 44px clamp(24px, 5vw, 72px); background: #FFFFFF; overflow-y: auto; }
.auth-card-v2 { width: min(410px, 100%); display: flex; flex-direction: column; gap: 0; padding: 0; background: transparent; border: 0; border-radius: 0; box-shadow: none; }
.auth-mobile-brand { display: none; margin-bottom: 36px; }
.auth-eyebrow { color: #0F766E; font-size: 10.5px; font-weight: 800; letter-spacing: 0.11em; text-transform: uppercase; }
.auth-title { margin: 11px 0 10px; color: var(--hr-navy-800); font-family: var(--hr-font-display); font-size: clamp(29px, 3vw, 36px); font-weight: 800; letter-spacing: -0.035em; line-height: 1.12; }
.auth-copy { margin: 0 0 25px; color: #5B7288; font-size: 13.5px; line-height: 1.65; }
.auth-field { width: 100%; margin-bottom: 4px; }
.auth-field .q-field__label { font-size: 12.5px; }
.auth-form-row { display: flex; align-items: center; justify-content: space-between; margin: 2px 0 12px; color: #6C8296; font-size: 11.5px; }
.auth-error { min-height: 22px; margin: 8px 0 6px; color: #A62B23; font-size: 12px; font-weight: 550; line-height: 1.5; }
.auth-submit { width: 100%; min-height: 46px; border-radius: 11px; font-weight: 700; background: linear-gradient(135deg, #0F6E8C, #0C526E) !important; box-shadow: 0 10px 24px rgba(15, 110, 140, 0.22); }
.auth-submit:hover { box-shadow: 0 13px 28px rgba(15, 110, 140, 0.3); }
.auth-secondary-btn { width: 100%; min-height: 44px; border-radius: 11px; border: 1px solid #D6E3ED !important; color: #28445F !important; }
.auth-signout-btn { background: #F4F8FB !important; color: #52677E !important; border-radius: 11px; }
.auth-footer-note { margin-top: 25px; padding-top: 20px; border-top: 1px solid #E7EEF5; color: #7A90A4; font-size: 11.5px; line-height: 1.65; text-align: center; }
.auth-footer-note a { color: #0B667C; font-weight: 650; text-decoration: none; }
.auth-security-note { display: block; margin-top: 10px; color: #8195A8; font-size: 10.5px; line-height: 1.6; text-align: center; }
.auth-state-icon { width: 54px; height: 54px; display: grid; place-items: center; margin-bottom: 20px; border-radius: 15px; background: #EAF5F8; color: #0F6E8C; font-size: 27px; }
.auth-state-action { width: 100%; min-height: 46px; border-radius: 11px; font-weight: 700; justify-content: center; }
.auth-back-link { margin-top: 17px; color: #0B667C; font-size: 12px; font-weight: 650; text-align: center; text-decoration: none; }
.auth-back-link:hover { color: #084C61; }
.auth-account-name { display: block; color: var(--hr-navy-800); font-family: var(--hr-font-display); font-size: 15px; font-weight: 750; }
.auth-account-email { display: block; margin-top: 3px; color: #61798F; font-size: 11.5px; }
.auth-signout-zone { margin-top: 23px; padding-top: 20px; border-top: 1px solid #E7EEF5; }
.auth-signout-copy { display: block; margin-bottom: 12px; color: #6B8298; font-size: 11.5px; line-height: 1.55; }
.auth-user-name { font-size: 12px; font-weight: 650; color: #1E3A55; }
.auth-user-email { display: block; margin-top: 2px; color: #6C8296; font-size: 10.5px; }
.auth-admin-topbar .account-popover { top: calc(100% + 10px); }
.auth-account-summary { display: flex; align-items: center; gap: 14px; margin: 4px 0 24px; padding: 16px; border-radius: 14px; background: #F4F8FB; border: 1px solid #DFE9F1; }
.auth-account-avatar { flex: none; width: 46px; height: 46px; display: grid; place-items: center; border-radius: 50%; background: linear-gradient(135deg, #0B2545, #15647D); color: #FFFFFF; font-family: var(--hr-font-display); font-size: 15px; font-weight: 800; }
.auth-account-summary strong { display: block; color: var(--hr-navy-800); font-size: 14px; }
.auth-account-summary span { display: block; color: #5B7288; font-size: 12px; margin-top: 2px; }
.auth-account-meta { display: grid; gap: 10px; margin: 0 0 24px; }
.auth-account-meta > div { display: flex; align-items: center; justify-content: space-between; gap: 14px; padding: 11px 13px; border-radius: 10px; background: #F8FBFD; border: 1px solid #E6EEF5; font-size: 12px; }
.auth-account-meta dt { color: #6C8296; }
.auth-account-meta dd { margin: 0; color: #1E3A55; font-weight: 650; text-align: right; }
.auth-section-label { margin: 4px 0 1px; color: var(--hr-navy-800); font-family: var(--hr-font-display); font-size: 15px; font-weight: 750; letter-spacing: -0.01em; }
.auth-status-positive { color: #0F7A65 !important; }
.auth-admin-layout { min-height: 100vh; background: #F3F7FB; display: block !important; padding: 0 !important; }
.auth-admin-topbar { height: 66px; display: flex; align-items: center; justify-content: space-between; gap: 16px; padding: 0 clamp(18px, 4vw, 48px); background: #FFFFFF; border-bottom: 1px solid #DCE6EF; }
.auth-admin-main { width: min(1080px, calc(100% - 36px)); margin: 0 auto; padding: 42px 0 64px; display: grid; grid-template-columns: minmax(0, 0.9fr) minmax(0, 1.1fr); gap: 28px; align-items: start; }
.auth-admin-main .auth-card-v2 { width: 100%; padding: 30px; border-radius: 20px; background: #FFFFFF; border: 1px solid #DCE6EF; box-shadow: var(--hr-shadow-soft); }
.auth-admin-back { display: inline-flex; align-items: center; gap: 6px; color: #0B667C; font-size: 12px; font-weight: 650; text-decoration: none; margin-bottom: 24px; }
.auth-admin-back .material-icons { font-size: 17px; }
.auth-admin-users { margin-top: 8px; }
.auth-user-list { display: grid; gap: 8px; margin-top: 14px; }
.auth-user-row { display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 11px 13px; border-radius: 10px; background: #F7FAFC; border: 1px solid #E4EDF4; font-size: 12px; }
.auth-user-row strong { display: block; color: #203C57; }
.auth-user-row span { color: #6C8296; font-size: 11px; }
.auth-user-role { flex: none; padding: 4px 8px; border-radius: 6px; background: #E8F5F3; color: #0F6E72; font-size: 10px; font-weight: 700; }

/* ==========================================================================
   Secondary workspaces keep all existing domain content with a shared skin
   ========================================================================== */
.workspace-shell { height: 100vh; height: 100dvh; min-height: 0; overflow: hidden; align-items: stretch; background: var(--hr-mist); font-family: var(--hr-font-body); }
.workspace-sidebar { width: 246px; min-width: 246px; height: 100vh; height: 100dvh; max-height: 100dvh; flex: 0 0 auto; align-self: flex-start; overflow: hidden; border-right: 1px solid rgba(255, 255, 255, 0.06); background: linear-gradient(180deg, #0B2545 0%, #081C35 100%); }
.legacy-sidebar { display: none !important; }
.workspace-sidebar-brand { border-bottom: 1px solid rgba(255, 255, 255, 0.08); }
.workspace-sidebar .brand-name { color: #FFFFFF; }
.workspace-sidebar .brand-ai { color: #7DE8DD; background: rgba(45, 212, 191, 0.14); }
.workspace-sidebar-content { gap: 22px; padding: 20px 12px; }
.sidebar-nav-host { display: flex; flex: 1; min-height: 0; }
.sidebar-v2 .workspace-sidebar-content { flex: 1; min-height: 0; overflow-y: auto; }
.sidebar-v2 .workspace-sidebar-content { scrollbar-width: thin; scrollbar-color: rgba(148, 183, 209, 0.35) transparent; overscroll-behavior: contain; }
.sidebar-v2 .workspace-nav-group:last-child { margin-top: auto; padding-top: 14px; border-top: 1px solid rgba(255, 255, 255, 0.08); }
.sidebar-scrim { display: none; }
.sidebar-context-note { margin-top: auto; padding: 13px 11px 3px; border-top: 1px solid rgba(255, 255, 255, 0.09); display: flex; flex-direction: column; gap: 4px; }
.sidebar-context-note span { color: #7898B6; font-size: 9px; font-weight: 750; letter-spacing: 0.09em; text-transform: uppercase; }
.sidebar-context-note strong { color: #C7D9E8; font-size: 11px; font-weight: 600; overflow-wrap: anywhere; }
.workspace-nav-heading { color: #7898B6; font-size: 9.5px; letter-spacing: 0.13em; padding: 0 12px 7px; }
.workspace-nav-link, .workspace-nav-disabled { min-height: 40px; padding: 0 12px; gap: 11px; border-radius: 9px; font-size: 13px; position: relative; }
.workspace-nav-link { color: #B8CADB; font-weight: 550; }
.workspace-nav-link:hover { color: #FFFFFF; background: rgba(255, 255, 255, 0.065); }
.workspace-nav-link-active { color: #8EEEE4; background: linear-gradient(90deg, rgba(45, 212, 191, 0.17), rgba(45, 212, 191, 0.06)); font-weight: 650; }
.workspace-nav-link-active::before { content: ""; position: absolute; left: 0; top: 9px; bottom: 9px; width: 3px; border-radius: 3px; background: #2DD4BF; }
.workspace-nav-disabled { color: #708CA5; }
.workspace-nav-state { color: #708CA5; }
.sidebar-close-button { color: #D4E4EF !important; }
.workspace-main { height: 100vh; height: 100dvh; min-width: 0; overflow-y: auto; overflow-x: hidden; overscroll-behavior: contain; scrollbar-gutter: stable; scrollbar-width: thin; scrollbar-color: #B9CCD9 transparent; }
.workspace-topbar { position: sticky; top: 0; z-index: 40; flex: none; min-height: 64px; border-bottom: 1px solid #DCE6EF; background: rgba(255, 255, 255, 0.97); padding: 0 26px; box-shadow: 0 1px 2px rgba(11, 37, 69, 0.035); backdrop-filter: none; }
.workspace-topbar-button { color: #2C4761 !important; }
.breadcrumbs { color: #6C8296; }
.breadcrumb-current { color: #16324D; font-weight: 650; }
.mobile-brand { color: var(--hr-navy-800); font-family: var(--hr-font-display); font-weight: 750; }
.workspace-nav-link .workspace-nav-icon, .workspace-nav-disabled .workspace-nav-icon { font-size: 19px; }
.workspace-content { width: min(1200px, 100%); min-width: 0; margin: 0 auto; padding: 30px 34px 54px; }
.page-heading { margin-bottom: 24px; }
.page-title { color: var(--hr-navy-800); font-size: clamp(26px, 2.7vw, 32px); font-weight: 800; letter-spacing: -0.04em; }
.page-description { margin-top: 7px; color: var(--hr-body); font-size: 13.5px; line-height: 1.65; max-width: 780px; }
.text-link, .public-nav-link { color: #0B667C; font-weight: 650; }
.text-link:hover { color: #094B5E; }
.empty-state { border-radius: 18px; border-color: var(--hr-line); background: #FFFFFF; box-shadow: var(--hr-shadow-soft); padding: 32px; }
.empty-state-icon { color: #7BA7B4; font-size: 32px; }
.empty-state-title { font-family: var(--hr-font-display); color: var(--hr-navy-800); font-weight: 750; }
.empty-state-copy { color: var(--hr-body); }
.workspace-area-summary, .workspace-overview-panel, .workspace-overview-section, .quality-panel, .hb-card, .accessibility-panel, .priority-kpi, .priority-components-panel, .priority-sensitivity-panel, .priority-map-panel, .resource-input-panel, .resource-scenario-panel, .resource-saved-solution-panel, .resource-results-section, .resource-map-panel, .resource-limitations { border-radius: 16px; border-color: var(--hr-line); box-shadow: var(--hr-shadow-soft); }
.workspace-overview-heading, .workspace-area-title { font-family: var(--hr-font-display); color: var(--hr-navy-800); font-weight: 750; }
.workspace-overview-copy { color: var(--hr-body); }
.workspace-module-link { border-radius: 12px; border-color: var(--hr-line); background: #FBFDFE; transition: border-color 140ms, box-shadow 140ms, transform 140ms; }
.workspace-module-link:hover { border-color: #A8DAD9; box-shadow: 0 10px 24px rgba(11, 37, 69, 0.07); transform: translateY(-1px); }
.workspace-module-title { font-family: var(--hr-font-display); font-weight: 700; color: var(--hr-navy-800); }
.hmap-badge { display: inline-flex; align-items: center; justify-content: center; min-height: 23px; padding: 0 8px; border-radius: 7px; border: 1px solid transparent; font-size: 10.5px; line-height: 1.2; font-weight: 700; letter-spacing: 0.015em; white-space: nowrap; }
.hmap-badge-ok { color: #0B6956; background: #E6F7F1; border-color: #C4EBDD; }
.hmap-badge-warn { color: #8A4B00; background: #FFF3D8; border-color: #F4DDB0; }
.hmap-badge-danger { color: #A12D25; background: #FDEDEB; border-color: #F4CDC8; }
.hmap-badge-muted { color: #536B82; background: #EEF3F7; border-color: #DBE6EE; }
.hmap-badge-info { color: #0B5A78; background: #E8F4FA; border-color: #C5E2EF; }
.hmap-panel { border: 1px solid var(--hr-line); border-radius: 16px; background: #FFFFFF; box-shadow: var(--hr-shadow-soft); padding: 20px 22px; }
.hmap-panel-heading { font-family: var(--hr-font-display); color: var(--hr-navy-800); font-size: 15px; font-weight: 750; letter-spacing: -0.015em; }
.hmap-supporting-copy, .hmap-layer-note, .hmap-layer-meta { color: var(--hr-body); }
.hmap-kpi-card, .accessibility-kpi, .priority-kpi { border: 1px solid var(--hr-line); border-radius: 16px; background: #FFFFFF; box-shadow: var(--hr-shadow-soft); }
.hmap-kpi-label, .accessibility-kpi-label, .priority-kpi-label { color: #617A90; font-size: 10.5px; font-weight: 750; letter-spacing: 0.075em; text-transform: uppercase; }
.hmap-kpi-value, .accessibility-kpi-value, .priority-kpi-value { font-family: var(--hr-font-display); color: var(--hr-navy-800); font-weight: 800; letter-spacing: -0.035em; }
.hmap-kpi-note, .accessibility-kpi-note, .priority-kpi-note { color: #6B8298; }
.hmap-panel .q-checkbox__label, .hmap-layer-checkbox .q-checkbox__label { color: #1C3853; font-weight: 600; }
.hmap-area-select { min-width: 200px; max-width: 245px; }
.caption, .hb-card-subtitle, .hb-meta-label, .hb-card-note { color: var(--hr-body); }
.hb-card, .accessibility-panel, .priority-kpi, .priority-components-panel, .priority-notice, .priority-quality-panel, .priority-method-panel { background: #FFFFFF; border-color: var(--hr-line); }
.hb-card-title, .priority-kpi-value, .resource-result-value, .resource-section-heading { font-family: var(--hr-font-display); color: var(--hr-navy-800); font-weight: 750; }
.hb-example-btn { border-color: #D9E5EE; border-radius: 10px; color: #284661; background: #F8FBFD; font-weight: 550; transition: border-color 140ms, background 140ms; }
.hb-example-btn .q-btn__content { justify-content: flex-start; text-align: left; line-height: 1.45; }
.assistant-more-prompts .q-expansion-item__content { display: flex; flex-direction: column; gap: 7px; padding: 5px 0 8px; }
.assistant-more-prompts .hb-example-btn { width: 100%; }
.hb-example-btn:hover { border-color: #8FD8D0; background: #EFF9F8; }
.hb-chat-panel { min-height: 390px; border-radius: 18px; background: #FFFFFF; }
.hb-msg-user { background: #E9F7F5; border-color: #BFE8E1; border-radius: 14px 14px 4px 14px; }
.hb-msg-agent { background: #F6F9FC; border-color: #E1EAF1; border-radius: 14px 14px 14px 4px; }
.hb-msg-role { color: #0F6E72; font-weight: 750; }
.hb-msg-text { color: #223D56; line-height: 1.65; }
.hb-controls { border-radius: 16px; }
.hb-banner-info { display: grid; grid-template-columns: 22px minmax(0, 1fr); gap: 6px 10px; align-items: start; padding: 16px 18px; border-radius: 14px; background: #EEF9F7; border: 1px solid #BFE8E0; color: #164F4D; margin-bottom: 16px; }
.hb-banner-info > .material-icons, .hb-banner-info > .q-icon { grid-column: 1; grid-row: 1; color: #0F766E; font-size: 20px; margin-top: 1px; }
.hb-banner-info .hb-banner-body { grid-column: 2; grid-row: 1; }
.hb-banner-info .hb-banner-title { color: #164F4D; font-size: 12.5px; line-height: 1.58; }
.hb-banner-info .hb-banner-copy { grid-column: 2; color: #3F696C; font-size: 11.5px; line-height: 1.6; padding-top: 5px; border-top: 1px solid rgba(15, 118, 110, 0.12); }
.hb-banner-info .hb-banner-emphasis { border-top: 0; padding-top: 0; color: #2B6364; }
.hr-banner-disclosure { grid-column: 1 / -1; margin-top: 2px; border: 1px solid rgba(15, 118, 110, 0.14); border-radius: 9px !important; background: rgba(255, 255, 255, 0.58) !important; box-shadow: none; }
.hr-banner-disclosure .q-expansion-item__container { font-size: 11.5px; }
.hr-banner-disclosure .q-item { min-height: 34px; padding: 0 10px; color: #245E60; }
.hr-banner-disclosure .q-expansion-item__content { display: flex; flex-direction: column; gap: 5px; padding: 0 12px 9px; }
.hr-banner-disclosure .hb-banner-copy { margin: 0; padding: 0; border: 0; color: #3F696C; font-size: 11px; line-height: 1.58; }
.hb-level-tabs { gap: 6px; }
.hb-tab-link { border-radius: 9px; padding: 8px 13px; color: #52677E; font-weight: 600; }
.hb-tab-active { color: #FFFFFF !important; background: #0F6E8C !important; border-color: #0F6E8C !important; box-shadow: 0 4px 12px rgba(15, 110, 140, 0.18); }
.resource-section-heading { color: var(--hr-navy-800); font-weight: 750; }
.resource-supporting-copy, .resource-provenance-copy { color: var(--hr-body); }
.resource-map-panel { overflow: hidden; }
.resource-status { border-radius: 12px; background: #EEF8F5; color: #0A6855; }
.quality-heading { font-family: var(--hr-font-display); color: var(--hr-navy-800); font-weight: 750; }
.diagnostics-main { padding-top: 40px; }
.diagnostics-row { border-color: var(--hr-line); border-radius: 12px; }
.data-toolbar, .data-table-container { border-radius: 16px; }
.data-toolbar { display: flex; flex-direction: column; align-items: stretch; gap: 10px; width: 100%; margin: 10px 0 16px; padding: 16px 18px; border: 1px solid var(--hr-line); border-radius: 16px; background: #FFFFFF; box-shadow: var(--hr-shadow-soft); }
.data-import-context { margin: 0 0 2px; color: #52677E; font-size: 12px; font-weight: 550; }
.data-toolbar-actions { display: grid; grid-template-columns: auto minmax(180px, 220px) minmax(280px, 1fr); align-items: start; gap: 12px 14px; width: 100%; }
.data-toolbar-actions > .data-secondary-button { min-height: 40px; align-self: start; color: #0B607A !important; border: 1px solid #C9DDE8 !important; border-radius: 10px; background: #F8FBFD !important; font-weight: 650; white-space: nowrap; }
.data-toolbar-actions > .data-secondary-button:hover { background: #EDF7F9 !important; border-color: #8FD3D3 !important; }
.data-toolbar-actions > .q-field { min-width: 0; width: 100%; }
.data-toolbar-actions > .quality-copy { grid-column: 1 / -1; margin: 0; color: #647D93; font-size: 11px; line-height: 1.55; }
.data-upload.q-uploader { width: 100% !important; max-width: none !important; min-width: 0; border: 1px solid #D4E2EC; border-radius: 12px; background: #FFFFFF; box-shadow: none !important; overflow: hidden; }
.data-upload .q-uploader__header { min-height: 48px; background: linear-gradient(120deg, #0B2545, #12415C) !important; color: #FFFFFF !important; }
.data-upload .q-uploader__header-content { display: flex; align-items: center; flex-wrap: nowrap; gap: 10px; min-height: 48px; padding: 7px 8px 7px 14px; }
.data-upload .q-uploader__header-content > div { display: flex !important; align-items: center; justify-content: flex-start !important; flex-wrap: nowrap; gap: 12px; width: 100%; }
.data-upload .q-uploader__header-content > div > .col { flex: 1 1 auto; min-width: 0; text-align: left; }
.data-upload .q-uploader__title { flex: 1; min-width: 0; color: #FFFFFF; font-family: var(--hr-font-display); font-size: 12.5px; font-weight: 700; text-align: left; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.data-upload .q-uploader__subtitle { flex: none; margin: 0; color: #B5D3E2; font-size: 10px; white-space: nowrap; }
.data-upload .q-uploader__header .q-btn { flex: 0 0 36px !important; width: 36px !important; min-width: 36px !important; max-width: 36px !important; height: 36px; min-height: 36px !important; padding: 0 !important; color: #E8FAFC !important; background: rgba(125, 232, 221, 0.14) !important; border: 1px solid rgba(125, 232, 221, 0.3) !important; border-radius: 9px !important; }
.data-upload .q-uploader__header .q-btn__content { width: 100%; min-width: 0; flex-wrap: nowrap; }
.data-upload .q-uploader__header .q-icon { color: #E8FAFC !important; font-size: 21px; }
.data-upload .q-uploader__list { min-height: 0 !important; padding: 0 !important; background: #FFFFFF; }
.data-upload .q-uploader__list.hidden { display: none !important; }
.data-upload .q-uploader__list:empty { display: none !important; }
.data-table { width: 100%; max-width: 100%; border: 1px solid var(--hr-line) !important; border-radius: 14px !important; background: #FFFFFF; box-shadow: var(--hr-shadow-soft); overflow: hidden; }
.data-table .q-table__container, .data-table .q-table__middle { max-width: 100%; overflow-x: auto; }
.data-table table { min-width: 820px; }
.data-table thead tr { background: #F3F8FB; }
.data-table th { padding: 11px 14px !important; color: #526B82 !important; font-size: 10px !important; font-weight: 750 !important; letter-spacing: 0.055em; text-transform: uppercase; text-align: left !important; white-space: nowrap; }
.data-table td { padding: 11px 14px !important; color: #28445F !important; font-size: 12px !important; text-align: left !important; border-color: #EDF2F6 !important; white-space: nowrap; }
.data-table tbody tr:hover { background: #F8FBFD !important; }
.data-table td:first-child { color: #16324D !important; font-weight: 600; }
.data-table .q-table__bottom { display: none; }

/* Dense domain workspaces: progressive disclosure and clearer control grids */
.resource-limitations-compact { padding: 0 !important; border: 0 !important; background: transparent !important; box-shadow: none !important; }
.resource-limitations-compact .hr-secondary-disclosure { border: 1px solid var(--hr-line); border-radius: 12px; background: #FFFFFF; }
.resource-limitations-compact .q-expansion-item__content { display: flex; flex-direction: column; gap: 6px; padding: 2px 14px 14px; }
.resource-limitations-compact .resource-limitation-item { margin: 0; color: #52677E !important; font-size: 11.5px !important; line-height: 1.6 !important; }
.accessibility-config-disclosure { max-width: 760px; margin: 4px 0 12px; background: rgba(255, 255, 255, 0.7) !important; }
.accessibility-config-disclosure .q-expansion-item__content { display: flex; flex-direction: column; gap: 5px; padding: 2px 12px 10px; }
.accessibility-config-disclosure .text-caption { margin: 0; color: #647D93; font-size: 11px; line-height: 1.55; }
.accessibility-controls { display: grid; grid-template-columns: minmax(0, 260px) minmax(0, 1fr); align-items: start; gap: 10px 16px; max-width: 860px; margin: 6px 0 8px; }
.accessibility-controls > .q-field { width: 100%; min-width: 0; height: auto !important; }
.accessibility-controls > .quality-copy { grid-column: 1 / -1; margin: 0; color: #647D93; font-size: 11px; line-height: 1.5; }
.accessibility-study-context, .accessibility-analysis-context { color: #52677E; font-size: 12px; line-height: 1.55; }
.accessibility-content .action-primary-button { min-height: 40px; margin: 4px 0 14px; }
.hb-controls { padding: 20px 22px; }
.hb-controls .hb-filter-row { align-items: center; gap: 12px 14px; margin-top: 10px; }
.hb-controls .hb-filter-row .q-field { flex: 1 1 190px; min-width: 170px; max-width: 240px; }
.hb-controls .hb-filter-row:first-of-type .hb-filter-select { flex: 0 1 250px; min-width: 220px; max-width: 260px; }
.hb-controls .q-checkbox__label { color: #28445F; font-size: 12px; }
.hb-controls .hb-filter-row + .hb-filter-row .q-field__label { font-size: 11px; }
.priority-sensitivity-panel { padding: 18px 22px; border-radius: 16px; background: #FFFFFF; border: 1px solid var(--hr-line); box-shadow: var(--hr-shadow-soft); }
.priority-sensitivity-panel .quality-heading { margin-bottom: 3px; }
.priority-sensitivity-panel .hb-card-subtitle { margin-bottom: 12px; font-size: 11.5px; }
.priority-sensitivity-panel .hr-secondary-disclosure { background: #F8FBFD !important; }

/* ==========================================================================
   Map-first workspace
   ========================================================================== */
.hr-app { display: flex; flex-direction: column; width: 100%; height: 100vh; height: 100dvh; min-height: 0; overflow: hidden; background: #E7EFF5; color: var(--hr-text); font-family: var(--hr-font-body); }
.app-topbar { position: relative; z-index: 1500; flex: none; min-height: 68px; display: flex; align-items: center; gap: 18px; padding: 0 20px; background: #FFFFFF; border-bottom: 1px solid var(--hr-line); box-shadow: 0 1px 2px rgba(11, 37, 69, 0.04); }
.app-topbar .brand-lockup { flex: none; }
.global-search-host { flex: 1; min-width: 0; display: flex; justify-content: center; }
.global-search { position: relative; display: flex; align-items: center; gap: 8px; width: min(540px, 100%); height: 42px; padding: 0 11px 0 13px; border-radius: 12px; border: 1px solid transparent; background: #F2F6FA; transition: background 140ms ease, border-color 140ms ease, box-shadow 140ms ease; }
.global-search:focus-within { background: #FFFFFF; border-color: #4FBFB5; box-shadow: 0 0 0 4px rgba(45, 212, 191, 0.15); }
.global-search > .hr-icon { font-size: 20px; color: #667F95; flex: none; }
.global-search input { flex: 1; min-width: 0; height: 100%; padding: 0; border: 0; outline: 0; background: transparent; color: var(--hr-navy-800); font: 500 13px var(--hr-font-body); }
.global-search input::placeholder { color: #748BA0; opacity: 1; }
.global-search input::-webkit-search-cancel-button { -webkit-appearance: none; }
.search-shortcut { flex: none; padding: 2px 6px; border-radius: 5px; border: 1px solid #D8E5EE; background: #FFFFFF; color: #71899D; font: 550 9.5px var(--hr-font-body); white-space: nowrap; }
.search-results { position: absolute; top: calc(100% + 9px); left: 0; right: 0; z-index: 2600; max-height: min(470px, 62vh); overflow-y: auto; padding: 6px; border-radius: 15px; background: #FFFFFF; border: 1px solid #D9E5EE; box-shadow: 0 24px 58px rgba(11, 37, 69, 0.22); }
.search-group-label { padding: 10px 11px 5px; color: #71899D; font-size: 9.5px; font-weight: 800; letter-spacing: 0.09em; text-transform: uppercase; }
.search-result { display: flex; align-items: center; gap: 11px; width: 100%; padding: 9px 10px; border: 0; border-radius: 10px; background: transparent; color: var(--hr-text); text-align: left; cursor: pointer; font-family: var(--hr-font-body); }
.search-result:hover, .search-result.is-active { background: #ECF7F8; }
.search-result-icon { flex: none; width: 34px; height: 34px; display: grid; place-items: center; border-radius: 9px; background: #E7F2F8; color: #0F6E8C; }
.search-result-icon .material-icons { font-size: 19px; }
.search-result-copy { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 1px; }
.search-result-copy strong { font-size: 12.5px; font-weight: 650; color: #17334E; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.search-result-copy small { font-size: 10.5px; color: #6F879C; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.search-result-kind { flex: none; color: #7890A5; font-size: 9.5px; font-weight: 650; }
.search-empty { padding: 24px 16px; text-align: center; color: #6B8298; font-size: 12px; line-height: 1.6; }
.topbar-actions { display: flex; align-items: center; gap: 10px; flex: none; }
.topbar-area { display: flex; align-items: center; }
.topbar-area .hmap-area-select { min-width: 195px; max-width: 220px; }
.topbar-area .q-field--outlined .q-field__control { height: 42px; min-height: 42px; border-radius: 11px; background: #F2F6FA; }
.topbar-area .q-field--outlined .q-field__control:before { border-color: transparent; }
.topbar-area .q-field--outlined .q-field__control:after { border-color: #4FBFB5; }
.topbar-area .q-field__label { display: none; }
.topbar-area .q-field__native { padding-top: 0 !important; padding-bottom: 0 !important; font-weight: 600; font-size: 12px; color: #1B3853; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.topbar-area .q-field__append { padding-left: 2px; color: #56748F; }
.account-menu-host { position: relative; flex: none; }
.account-menu { position: relative; }
.account-trigger { list-style: none; display: flex; align-items: center; gap: 1px; padding: 2px 4px 2px 2px; border-radius: 999px; cursor: pointer; color: #607A91; }
.account-trigger::-webkit-details-marker { display: none; }
.account-trigger:hover { background: #F0F5F9; }
.account-trigger .hr-icon { font-size: 18px; }
.account-avatar { flex: none; width: 34px; height: 34px; display: grid; place-items: center; border-radius: 50%; color: #FFFFFF; background: linear-gradient(135deg, #0B2545, #15647D); font-family: var(--hr-font-display); font-size: 11.5px; font-weight: 800; letter-spacing: 0.02em; }
.account-avatar-large { width: 43px; height: 43px; font-size: 14px; }
.account-popover { position: absolute; right: 0; top: calc(100% + 10px); z-index: 2700; width: 300px; padding: 9px; border-radius: 16px; background: #FFFFFF; border: 1px solid #D8E4ED; box-shadow: 0 24px 60px rgba(11, 37, 69, 0.2); animation: hrPop 150ms ease-out; }
.account-identity { display: flex; align-items: flex-start; gap: 11px; padding: 9px 8px 7px; }
.account-identity > div { min-width: 0; }
.account-identity strong { display: block; font-size: 13px; color: #15314C; }
.account-identity span { display: block; margin-top: 2px; color: #49637C; font-size: 11.5px; overflow-wrap: anywhere; }
.account-identity small { display: block; margin-top: 5px; color: #71899D; font-size: 10.5px; line-height: 1.45; }
.account-divider { height: 1px; margin: 5px 0; background: #E8EFF5; }
.account-link { display: flex; align-items: center; gap: 9px; width: 100%; padding: 9px 9px; border: 0; border-radius: 8px; background: transparent; color: #28445F; font: 550 12.5px var(--hr-font-body); text-align: left; text-decoration: none; cursor: pointer; }
.account-link:hover { background: #F0F6FA; color: #12324D; }
.account-link .hr-icon { font-size: 18px; color: #5A7B94; }
.account-signout { color: #A7352D; }
.account-signout .hr-icon { color: #B9544D; }
.topbar-signin { color: #0B667C; font-size: 12.5px; font-weight: 650; text-decoration: none; }
.app-body { position: relative; flex: 1; min-height: 0; display: grid; grid-template-columns: 78px 348px minmax(0, 1fr); }
.hr-app.layers-closed .app-body { grid-template-columns: 78px 0 minmax(0, 1fr); }
.app-rail-host { min-width: 0; width: 78px; height: 100%; z-index: 1400; }
.app-rail { width: 78px; height: 100%; display: flex; flex-direction: column; align-items: stretch; gap: 4px; padding: 14px 8px; background: linear-gradient(180deg, #0B2545 0%, #081C35 100%); color: #8FAAC2; box-shadow: inset -1px 0 rgba(255, 255, 255, 0.045); overflow-y: auto; overflow-x: hidden; }
.rail-item { appearance: none; width: 100%; min-height: 62px; flex: none; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 5px; position: relative; padding: 5px 2px; border: 0; border-radius: 12px; background: transparent; color: #8FAAC2; font-family: var(--hr-font-body); text-align: center; text-decoration: none; cursor: pointer; transition: background 140ms ease, color 140ms ease; }
.rail-item .hr-icon { font-size: 22px; }
.rail-label { font-size: 9.5px; font-weight: 650; letter-spacing: 0.015em; line-height: 1.15; white-space: nowrap; }
.rail-item:hover { color: #E1F3F8; background: rgba(255, 255, 255, 0.07); }
.rail-item:focus-visible { outline: 2px solid #5EEAD4; outline-offset: -2px; }
.rail-item[aria-expanded="true"] { color: #C7F5EF; background: rgba(255, 255, 255, 0.065); }
.rail-active { color: #7DE8DD !important; background: linear-gradient(135deg, rgba(45, 212, 191, 0.2), rgba(14, 165, 233, 0.1)) !important; }
.rail-active::before { content: ""; position: absolute; left: 0; top: 15px; bottom: 15px; width: 3px; border-radius: 3px; background: #2DD4BF; }
.map-layer-drawer { min-width: 0; height: 100%; display: flex; flex-direction: column; position: relative; z-index: 1000; overflow: hidden; background: #FFFFFF; border-right: 1px solid var(--hr-line); transition: opacity 160ms ease; }
.hr-app.layers-closed .map-layer-drawer { visibility: hidden; opacity: 0; pointer-events: none; }
.drawer-header { flex: none; display: flex; align-items: flex-start; justify-content: space-between; gap: 12px; padding: 21px 20px 15px 22px; }
.drawer-eyebrow { display: block; margin-bottom: 5px; color: #0F766E; font-size: 9.5px; font-weight: 800; letter-spacing: 0.11em; text-transform: uppercase; }
.drawer-title { margin: 0; color: var(--hr-navy-800); font-family: var(--hr-font-display); font-size: 20px; font-weight: 800; line-height: 1.17; letter-spacing: -0.032em; }
.drawer-subtitle { display: block; margin-top: 5px; color: #6B8298; font-size: 11px; }
.icon-button { flex: none; width: 34px; height: 34px; display: grid; place-items: center; padding: 0; border: 0; border-radius: 9px; background: #F1F6FA; color: #526D85; cursor: pointer; transition: background 140ms ease, color 140ms ease; }
.icon-button:hover { background: #E4EFF5; color: #173A55; }
.icon-button .material-icons { font-size: 19px; }
.drawer-scroll { flex: 1; min-height: 0; overflow-y: auto; padding: 0 19px 24px; scrollbar-width: thin; scrollbar-color: #C9DBE6 transparent; }
.drawer-scroll:not(.drawer-scroll-layers) { flex: none; overflow: visible; padding-bottom: 0; }
.drawer-alert { display: flex; align-items: flex-start; gap: 9px; margin: 0 0 12px; padding: 11px 12px; border-radius: 10px; border: 1px solid #F1D7A8; background: #FFF8E8; color: #7F4A07; font-size: 11px; line-height: 1.55; }
.drawer-alert .material-icons { flex: none; font-size: 17px; margin-top: 1px; }
.drawer-alert-danger { border-color: #F1C7C2; background: #FEF0EE; color: #962D24; }
.drawer-alert-info { border-color: #C9E3EB; background: #EEF8FB; color: #235B72; }
.hr-app .map-layer-drawer .hmap-panel { margin: 0; padding: 16px 2px 18px; border: 0; border-top: 1px solid #E8EFF5; border-radius: 0; background: transparent; box-shadow: none; }
.hr-app .map-layer-drawer .hmap-panel-heading { margin: 0 0 10px; color: var(--hr-navy-800); font-family: var(--hr-font-display); font-size: 13px; font-weight: 750; letter-spacing: -0.01em; }
.hr-app .map-layer-drawer .hmap-supporting-copy { color: #647D93; font-size: 11.5px; line-height: 1.6; }
.hmap-layer-row { padding: 11px 1px 12px; }
.hmap-layer-row + .hmap-layer-row { border-top: 1px solid #EEF3F7; }
.hmap-layer-row .hmap-layer-header { align-items: flex-start; gap: 8px; }
.hmap-layer-row .hmap-layer-checkbox { flex: 1; min-width: 0; padding: 0; }
.hmap-layer-row .hmap-layer-checkbox .q-checkbox__inner--truthy { color: #0F766E !important; }
.hmap-layer-row .hmap-layer-checkbox .q-checkbox__bg { border-radius: 5px; }
.hmap-layer-row .hmap-layer-meta { margin: 3px 0 0 34px; color: #7A91A5; font-size: 10.5px; line-height: 1.5; }
.hmap-layer-row .hmap-layer-note { margin: 5px 0 0 34px; color: #657D93; font-size: 10.5px; line-height: 1.55; }
.hmap-layer-disclosure { width: calc(100% - 34px) !important; margin: 3px 0 0 34px !important; border: 0 !important; background: transparent !important; color: #647D93 !important; box-shadow: none !important; }
.hmap-layer-disclosure .q-item { min-height: 28px !important; padding: 0 2px !important; color: #627D94; }
.hmap-layer-disclosure .q-item__label { padding: 0 !important; font-size: 10.5px !important; font-weight: 550; line-height: 1.4 !important; }
.hmap-layer-disclosure .q-expansion-item__toggle-icon { color: #7890A5; font-size: 17px; }
.hmap-layer-disclosure .q-expansion-item__content { display: flex; flex-direction: column; gap: 5px; padding: 4px 2px 8px; }
.hmap-layer-disclosure .hmap-layer-note { margin: 0 !important; color: #647D93; font-size: 10.5px; line-height: 1.58; }
.hmap-layer-source { color: #7A91A5; font-size: 10px; line-height: 1.5; overflow-wrap: anywhere; }
.hmap-inline-warn { display: flex; align-items: flex-start; gap: 7px; margin: 8px 0; padding: 9px 10px; border-radius: 9px; background: #FFF6E6; color: #87500B; font-size: 10.5px; line-height: 1.5; }
.hmap-inline-warn .material-icons { font-size: 15px; margin-top: 1px; }
.map-stage { position: relative; min-width: 0; min-height: 0; height: 100%; overflow: hidden; background: #DCE9F1; isolation: isolate; }
.map-empty-overlay { position: absolute; inset: 0; z-index: 3; display: grid; place-items: center; padding: 24px; background: rgba(231, 239, 245, 0.86); }
.map-empty-overlay .empty-state { width: min(420px, 100%); }
.map-stage .map-leaflet { position: absolute; inset: 0; z-index: 1; width: 100%; height: 100% !important; border: 0; border-radius: 0; }
.map-stage .leaflet-container { font-family: var(--hr-font-body); background: #DDEAF2; }
.map-stage .leaflet-control-zoom { display: none; }
.map-stage .leaflet-control-attribution { background: rgba(255, 255, 255, 0.82) !important; color: #526A80; font-size: 9.5px; padding: 2px 6px; border-radius: 6px 0 0 0; }
.map-stage .leaflet-control-attribution a { color: #0B667C; }
.map-stage .leaflet-tooltip { border: 0; border-radius: 9px; background: #FFFFFF; color: #17324C; font-family: var(--hr-font-body); font-size: 11.5px; line-height: 1.5; box-shadow: 0 10px 30px rgba(11, 37, 69, 0.2); padding: 9px 11px; }
.map-stage .leaflet-tooltip-top:before { border-top-color: #FFFFFF; }
.map-stage .leaflet-interactive:focus { outline: none; }
.map-stage .leaflet-interactive:focus-visible { outline: 3px solid #0B6E8C; outline-offset: 2px; }
.map-controls-host { position: absolute; top: 18px; right: 18px; z-index: 900; }
.map-controls { display: flex; flex-direction: column; overflow: hidden; border-radius: 12px; border: 1px solid rgba(209, 224, 235, 0.95); background: #FFFFFF; box-shadow: 0 8px 25px rgba(11, 37, 69, 0.17); }
.map-control { appearance: none; width: 41px; height: 41px; display: grid; place-items: center; padding: 0; border: 0; border-bottom: 1px solid #E8EFF5; background: #FFFFFF; color: #26445F; cursor: pointer; transition: background 130ms ease, color 130ms ease; }
.map-control:last-child { border-bottom: 0; }
.map-control:hover { background: #EDF7F9; color: #0B6E8C; }
.map-control:active { background: #DFF1F5; }
.map-control .hr-icon { font-size: 20px; }
.map-control[aria-expanded="true"] { background: #E7F6F4; color: #0F766E; }
.hr-app.legend-open .map-control[data-map-action="legend"] { background: #E7F6F4; color: #0F766E; }
.map-context-pill { position: absolute; top: 18px; left: 18px; z-index: 800; display: flex; align-items: center; gap: 11px; padding: 9px 10px 9px 13px; border-radius: 13px; background: rgba(255, 255, 255, 0.96); border: 1px solid rgba(215, 228, 237, 0.95); box-shadow: 0 8px 25px rgba(11, 37, 69, 0.13); max-width: calc(100% - 90px); }
.map-context-pill .context-dot { flex: none; width: 8px; height: 8px; border-radius: 50%; background: #14B8A6; box-shadow: 0 0 0 4px rgba(20, 184, 166, 0.13); }
.map-context-pill div { min-width: 0; display: flex; flex-direction: column; }
.map-context-pill strong { color: var(--hr-navy-800); font-family: var(--hr-font-display); font-size: 13px; font-weight: 750; line-height: 1.2; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.map-context-pill small { color: #6B8298; font-size: 10px; margin-top: 1px; white-space: nowrap; }
.map-context-open { appearance: none; flex: none; border: 0; border-radius: 8px; padding: 8px 11px; background: #0B2545; color: #E9FAF7; font: 650 10.5px var(--hr-font-body); cursor: pointer; transition: background 140ms ease; }
.map-context-open:hover { background: #134367; }
.map-legend-popup { display: none; position: absolute; left: 18px; bottom: 28px; z-index: 900; width: min(286px, calc(100% - 36px)); max-height: calc(100% - 120px); overflow-y: auto; padding: 15px 16px; border-radius: 14px; background: #FFFFFF; border: 1px solid #D6E3ED; box-shadow: 0 16px 42px rgba(11, 37, 69, 0.2); }
.hr-app.legend-open .map-legend-popup { display: block; animation: hrPanelIn 180ms ease-out; }
.map-legend-popup .legend-heading { display: flex; align-items: center; justify-content: space-between; margin: 0 0 6px; color: var(--hr-navy-800); font-family: var(--hr-font-display); font-size: 13px; font-weight: 750; }
.hmap-legend-group { padding: 10px 0 2px; }
.hmap-legend-group + .hmap-legend-group { border-top: 1px solid #EDF2F6; margin-top: 4px; }
.hmap-legend-title { color: #203C57; font-size: 11.5px; font-weight: 700; }
.hmap-legend-items { display: flex; flex-direction: column; gap: 6px; margin-top: 8px; }
.hmap-legend-item { display: flex; align-items: center; gap: 8px; }
.hmap-legend-label { color: #526B82; font-size: 10.5px; line-height: 1.35; }
.hmap-swatch { flex: none; width: 12px; height: 12px; border-radius: 3px; display: inline-block; }
.hmap-swatch-circle { border-radius: 50%; }
.hmap-swatch-boundary { background: transparent !important; border: 2px solid #134E4A; border-radius: 3px; }
.hmap-swatch-candidate { border-radius: 50%; border: 2px dashed #78350F; }
.context-panel { position: absolute; top: 18px; right: 18px; bottom: 18px; z-index: 1100; width: min(390px, calc(100% - 36px)); display: flex; flex-direction: column; overflow: hidden; border-radius: 20px; border: 1px solid rgba(212, 227, 238, 0.96); background: #FFFFFF; box-shadow: 0 28px 65px rgba(8, 31, 55, 0.25); transform: translateX(calc(100% + 32px)); opacity: 0; pointer-events: none; transition: transform 250ms cubic-bezier(0.2, 0.75, 0.2, 1), opacity 180ms ease; }
.hr-app.intel-open .context-panel { transform: translateX(0); opacity: 1; pointer-events: auto; }
.context-header { flex: none; display: flex; align-items: flex-start; justify-content: space-between; gap: 12px; padding: 20px 20px 15px 22px; border-bottom: 1px solid #E8EFF5; background: linear-gradient(180deg, #F8FBFE, #FFFFFF); }
.context-heading { min-width: 0; }
.context-eyebrow { display: block; margin-bottom: 5px; color: #0F766E; font-size: 9.5px; font-weight: 800; letter-spacing: 0.105em; text-transform: uppercase; }
.context-title { margin: 0; color: var(--hr-navy-800); font-family: var(--hr-font-display); font-size: 23px; font-weight: 800; line-height: 1.15; letter-spacing: -0.035em; overflow-wrap: anywhere; }
.context-subtitle { display: block; margin-top: 5px; color: #6B8298; font-size: 11px; line-height: 1.4; }
.context-scroll { flex: 1; min-height: 0; overflow-y: auto; padding: 19px 21px 24px; scrollbar-width: thin; scrollbar-color: #C9DBE6 transparent; }
.context-section + .context-section { margin-top: 21px; padding-top: 19px; border-top: 1px solid #EAF0F5; }
.context-section-label { display: flex; align-items: center; gap: 7px; margin: 0 0 10px; color: #617A90; font-size: 9.5px; font-weight: 800; letter-spacing: 0.09em; text-transform: uppercase; }
.context-section-label .material-icons { font-size: 15px; color: #0F766E; }
.context-kpi-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; }
.context-kpi { padding: 11px 12px 10px; border-radius: 11px; border: 1px solid #E3ECF3; background: linear-gradient(180deg, #FAFCFE, #F5F9FC); }
.context-kpi-label { display: block; color: #6B8298; font-size: 9px; font-weight: 750; letter-spacing: 0.055em; text-transform: uppercase; line-height: 1.3; }
.context-kpi-value { display: block; margin-top: 4px; color: var(--hr-navy-800); font-family: var(--hr-font-display); font-size: 21px; font-weight: 800; letter-spacing: -0.035em; line-height: 1.15; font-variant-numeric: tabular-nums; overflow-wrap: anywhere; }
.context-kpi-note { display: block; margin-top: 4px; color: #71899D; font-size: 9.5px; line-height: 1.45; overflow-wrap: anywhere; }
.context-inline-meta { display: block; margin-top: 5px; color: #6B8298; font-size: 10px; line-height: 1.4; }
.priority-summary { display: flex; align-items: center; gap: 17px; }
.score-ring { --score: 0; position: relative; flex: none; width: 98px; height: 98px; border-radius: 50%; background: conic-gradient(#0D9488 calc(var(--score) * 1%), #E5EEF4 0); display: grid; place-items: center; }
.score-ring::before { content: ""; position: absolute; inset: 7px; border-radius: 50%; background: #FFFFFF; box-shadow: inset 0 0 0 1px #EDF2F6; }
.score-ring > div { position: relative; z-index: 1; display: flex; flex-direction: column; align-items: center; line-height: 1; }
.score-ring > div > div { display: flex; flex-direction: column; align-items: center; line-height: 1; }
.score-ring strong { color: var(--hr-navy-800); font-size: 26px; font-weight: 800; letter-spacing: -0.04em; font-variant-numeric: tabular-nums; }
.score-ring small { margin-top: 3px; color: #738A9E; font-size: 9.5px; font-weight: 600; }
.score-ring.unavailable { background: #E5EEF4; }
.score-ring.unavailable strong { font-size: 14px; letter-spacing: -0.02em; color: #657F95; }
.priority-summary-copy { min-width: 0; }
.priority-summary-copy h3 { margin: 7px 0 6px; color: var(--hr-navy-800); font-family: var(--hr-font-display); font-size: 17px; font-weight: 750; line-height: 1.25; letter-spacing: -0.02em; }
.priority-summary-copy p { margin: 0; color: #637C92; font-size: 11px; line-height: 1.58; }
.context-reason { margin: 14px 0 0; padding: 10px 12px; border-radius: 10px; background: #FFF7E8; border: 1px solid #F3DDB2; color: #80500F; font-size: 11px; line-height: 1.55; }
.dimension-list { display: grid; gap: 0; margin-top: 14px; }
.dimension-row { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 6px 10px; align-items: center; padding: 10px 0; border-bottom: 1px solid #EDF2F6; }
.dimension-row:last-child { border-bottom: 0; }
.dimension-name { display: flex; flex-direction: column; min-width: 0; }
.dimension-name strong { color: #24415C; font-size: 11.5px; font-weight: 650; }
.dimension-name small { color: #748BA0; font-size: 10px; margin-top: 2px; }
.dimension-note { color: #748BA0; font-size: 9.5px; line-height: 1.42; margin-top: 2px; overflow-wrap: anywhere; }
.dimension-score { color: #173A55; font-size: 12px; font-weight: 750; font-variant-numeric: tabular-nums; }
.dimension-score.unavailable { color: #8A9DAF; font-weight: 600; }
.dimension-track { grid-column: 1 / -1; height: 5px; border-radius: 99px; background: #E9F0F5; overflow: hidden; }
.dimension-track i { display: block; height: 100%; border-radius: inherit; background: linear-gradient(90deg, #0F766E, #2DD4BF); }
.dimension-track.unavailable { background: repeating-linear-gradient(90deg, #E7EEF4 0 6px, #F6F9FB 6px 10px); }
.context-link-row { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 14px; }
.context-link { display: inline-flex; align-items: center; gap: 5px; padding: 8px 10px; border-radius: 8px; border: 1px solid #D7E5EE; background: #F8FBFD; color: #0B607A; font-size: 10.5px; font-weight: 650; text-decoration: none; }
.context-link:hover { background: #ECF7F9; border-color: #A9D9DB; color: #084C61; }
.context-link .material-icons { font-size: 14px; }
.context-link-primary { background: #0B2545; color: #F0FAFD; border-color: #0B2545; }
.context-link-primary:hover { background: #143D61; color: #FFFFFF; border-color: #143D61; }
.context-observation-list { display: grid; gap: 0; margin: 0; padding: 0; list-style: none; }
.context-observation-list li { display: flex; align-items: baseline; justify-content: space-between; gap: 12px; padding: 9px 0; border-bottom: 1px solid #EDF2F6; }
.context-observation-list li:last-child { border-bottom: 0; }
.context-observation-list span { color: #526C83; font-size: 11.5px; }
.context-observation-list strong { color: #173A55; font-size: 11.5px; font-weight: 650; text-align: right; }
.context-observation-list small { color: #7A90A4; font-size: 10px; }
.context-note { margin: 10px 0 0; color: #6A8298; font-size: 10.5px; line-height: 1.6; }
.context-levels { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 7px; margin-top: 11px; }
.context-level { padding: 9px 8px; border-radius: 9px; border: 1px solid #E4EDF4; background: #F8FBFD; text-align: center; }
.context-level strong { display: block; color: #173A55; font-family: var(--hr-font-display); font-size: 15px; font-weight: 800; line-height: 1; }
.context-level span { display: block; margin-top: 4px; color: #70889D; font-size: 9px; line-height: 1.3; }
.context-level-value { display: block; color: #173A55; font-family: var(--hr-font-display); font-size: 17px; font-weight: 800; line-height: 1; }
.context-level-label { display: block; margin-top: 4px; color: #70889D; font-size: 8.5px; line-height: 1.3; }
.context-disclosure { border: 1px solid #E2ECF3; border-radius: 11px; background: #FAFCFE; overflow: hidden; }
.context-disclosure + .context-disclosure { margin-top: 8px; }
.context-disclosure summary { list-style: none; display: flex; align-items: center; justify-content: space-between; gap: 10px; padding: 11px 12px; cursor: pointer; color: #203D58; font-size: 11.5px; font-weight: 650; }
.context-disclosure summary::-webkit-details-marker { display: none; }
.context-disclosure summary::after { content: "expand_more"; font-family: "Material Icons"; font-size: 18px; color: #6B859B; transition: transform 160ms ease; }
.context-disclosure[open] summary::after { transform: rotate(180deg); }
.context-disclosure-body { padding: 0 12px 12px; border-top: 1px solid #EAF1F6; }
.context-disclosure-body .hmap-panel { padding: 12px 0 0; border: 0; border-radius: 0; background: transparent; box-shadow: none; }
.context-disclosure-body .hmap-panel-heading { color: #1D3B57; font-family: var(--hr-font-display); font-size: 12px; font-weight: 750; margin-bottom: 7px; }
.context-disclosure-body .hmap-prov-row { display: flex; flex-direction: column; gap: 2px; padding: 6px 0; border-bottom: 1px solid #EDF2F6; }
.context-disclosure-body .hmap-prov-label { color: #738BA0; font-size: 9.5px; font-weight: 700; letter-spacing: 0.04em; text-transform: uppercase; }
.context-disclosure-body .hmap-prov-value { color: #2A465F; font-size: 10.5px; line-height: 1.5; text-align: left; overflow-wrap: anywhere; }
.context-disclosure-body .hmap-limitation-item, .context-disclosure-body .hmap-supporting-copy { margin: 6px 0 0; color: #5C748A; font-size: 10.5px; line-height: 1.6; }
.context-disclosure-body .hmap-prov-row + .hmap-prov-row { margin-top: 0; }
.facility-hero { display: flex; align-items: center; gap: 14px; margin-bottom: 17px; }
.facility-glyph { flex: none; width: 54px; height: 54px; display: grid; place-items: center; border-radius: 16px; color: #0F6E8C; background: #E8F4FA; border: 1px solid #CBE4F0; }
.facility-glyph .material-icons { font-size: 27px; }
.facility-hero h3 { margin: 0; color: var(--hr-navy-800); font-family: var(--hr-font-display); font-size: 19px; font-weight: 750; line-height: 1.25; letter-spacing: -0.025em; overflow-wrap: anywhere; }
.facility-hero p { margin: 4px 0 0; color: #6B8399; font-size: 11px; text-transform: capitalize; }
.facility-facts { display: grid; gap: 8px; margin: 0; }
.facility-fact { display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 10px 12px; border-radius: 10px; background: #F7FAFC; border: 1px solid #E6EEF5; }
.facility-fact dt { color: #6A8297; font-size: 10.5px; }
.facility-fact dd { margin: 0; color: #1C3954; font-size: 11.5px; font-weight: 650; text-align: right; overflow-wrap: anywhere; }
.facility-verification { display: flex; align-items: flex-start; gap: 9px; margin-top: 14px; padding: 11px 12px; border-radius: 10px; background: #FFF8E9; border: 1px solid #F1DDB7; color: #7A4E12; font-size: 10.5px; line-height: 1.58; }
.facility-verification .material-icons { flex: none; font-size: 17px; margin-top: 1px; color: #B27316; }
.facility-provenance { margin: 13px 0 0; color: #617A90; font-size: 10.5px; line-height: 1.62; }
.facility-back { width: 100%; margin-top: 16px; min-height: 38px; appearance: none; display: inline-flex; align-items: center; justify-content: center; gap: 6px; border: 1px solid #D7E5EE; border-radius: 10px; background: #FFFFFF; color: #0B607A; font: 650 11.5px var(--hr-font-body); cursor: pointer; }
.facility-back:hover { background: #F1F9FA; border-color: #A9DADB; }
.facility-back .material-icons { font-size: 17px; }
.ai-cta { display: flex; align-items: center; gap: 11px; margin-top: 17px; padding: 13px 14px; border-radius: 13px; background: linear-gradient(135deg, #0B2545, #123D5D); color: #FFFFFF; text-decoration: none; box-shadow: 0 10px 24px rgba(11, 37, 69, 0.16); }
.ai-cta:hover { color: #FFFFFF; background: linear-gradient(135deg, #103557, #17496C); }
.ai-cta > .material-icons { color: #7DE8DD; font-size: 21px; }
.ai-cta div { flex: 1; min-width: 0; }
.ai-cta strong { display: block; font-family: var(--hr-font-display); font-size: 12.5px; font-weight: 700; }
.ai-cta small { display: block; margin-top: 2px; color: #B5D3E2; font-size: 10px; line-height: 1.4; }
.ai-cta > .material-icons:last-child { font-size: 18px; color: #B5D3E2; }

/* Map workspace responsive */
@media (max-width: 1120px) {
  .app-topbar { gap: 12px; padding: 0 14px; }
  .topbar-area .hmap-area-select { min-width: 165px; max-width: 180px; }
  .search-shortcut { display: none; }
}
@media (max-width: 1024px) {
  .topbar-classification { display: none !important; }
  .app-body, .hr-app.layers-closed .app-body { grid-template-columns: 76px minmax(0, 1fr); }
  .app-rail-host, .app-rail { width: 76px; }
  .map-layer-drawer { position: absolute; left: 88px; top: 14px; bottom: 14px; width: min(344px, calc(100% - 102px)); height: auto; border: 1px solid #D6E3ED; border-radius: 18px; box-shadow: var(--hr-shadow-float); transition: transform 220ms cubic-bezier(0.2, 0.75, 0.2, 1), opacity 160ms ease, visibility 160ms ease; }
  .hr-app.layers-closed .map-layer-drawer { transform: translateX(-14px); }
  .context-panel { width: min(370px, calc(100% - 106px)); }
  .drawer-header { padding: 19px 17px 14px 19px; }
  .drawer-scroll { padding: 0 16px 20px; }
}
@media (max-width: 520px) {
  .app-topbar .brand-wordmark { display: none; }
  .app-topbar .brand-lockup { gap: 0; }
}
@media (max-width: 760px) {
  .app-topbar { display: grid; grid-template-columns: auto minmax(0, 1fr) auto; grid-template-areas: "brand search account" "area area area"; gap: 8px; padding: 9px 12px 10px; min-height: 0; }
  .app-topbar > .brand-lockup { grid-area: brand; }
  .global-search-host { grid-area: search; justify-content: stretch; }
  .topbar-actions { display: contents; }
  .topbar-area { grid-area: area; display: block; }
  .account-menu-host { grid-area: account; justify-self: end; align-self: center; }
  .topbar-actions > .hmap-badge { display: none; }
  .global-search { width: 100%; height: 38px; padding: 0 9px; border-radius: 10px; }
  .global-search input { font-size: 12px; }
  .topbar-area .hmap-area-select { min-width: 0; max-width: none; width: 100%; }
  .topbar-area .q-field--outlined .q-field__control { height: 36px; min-height: 36px; border-radius: 9px; background: #F2F6FA; }
  .topbar-area .q-field__native { font-size: 11.5px; }
  .hr-app { padding-bottom: 64px; }
  .app-body, .hr-app.layers-closed .app-body { display: block; }
  .app-body { margin-bottom: -1px; }
  .app-rail-host { position: fixed; left: 0; right: 0; bottom: 0; width: 100%; height: 64px; z-index: 1800; }
  .app-rail { width: 100%; height: 64px; flex-direction: row; align-items: stretch; gap: 2px; padding: 4px 6px; border-top: 1px solid rgba(255, 255, 255, 0.08); box-shadow: 0 -8px 24px rgba(8, 31, 55, 0.22); overflow: hidden; }
  .rail-item { flex: 1; width: auto; min-width: 0; min-height: 54px; gap: 2px; padding: 4px 1px; border-radius: 10px; }
  .rail-item .hr-icon { font-size: 21px; }
  .rail-label { font-size: 9px; }
  .rail-active::before { left: 50%; top: auto; bottom: 0; width: 22px; height: 3px; transform: translateX(-50%); border-radius: 3px 3px 0 0; }
  .map-stage { width: 100%; height: 100%; }
  .map-layer-drawer { position: fixed; left: 0; right: 0; top: auto; bottom: 64px; width: 100%; height: min(60dvh, 550px); border: 0; border-top: 1px solid #D6E3ED; border-radius: 20px 20px 0 0; box-shadow: 0 -20px 50px rgba(8, 31, 55, 0.26); }
  .hr-app.layers-closed .map-layer-drawer { transform: translateY(18px); }
  .map-layer-drawer::before, .context-panel::before { content: ""; position: absolute; top: 8px; left: 50%; width: 36px; height: 4px; border-radius: 4px; background: #D0DFE9; transform: translateX(-50%); z-index: 2; }
  .drawer-header { padding: 20px 17px 12px 20px; }
  .map-controls-host { top: 12px; right: 12px; }
  .hr-map-tile-loading { top: 64px; }
  .map-control { width: 40px; height: 40px; }
  .map-context-pill { top: 12px; left: 12px; padding: 8px 9px 8px 11px; max-width: calc(100% - 70px); }
  .map-context-pill small { display: none; }
  .map-context-open { padding: 7px 8px; }
  .map-legend-popup { left: 12px; right: 12px; bottom: 14px; width: auto; max-height: 44%; }
  .context-panel { position: fixed; left: 0; right: 0; top: auto; bottom: 64px; width: 100%; max-height: 74dvh; border: 0; border-top: 1px solid #D6E3ED; border-radius: 20px 20px 0 0; box-shadow: 0 -24px 55px rgba(8, 31, 55, 0.28); transform: translateY(calc(100% + 80px)); }
  .hr-app.intel-open .context-panel { transform: translateY(0); }
  .context-header { padding: 22px 17px 13px 20px; }
  .context-title { font-size: 21px; }
  .context-scroll { padding: 16px 19px 22px; }
  .account-popover { position: fixed; right: 10px; top: 58px; width: min(300px, calc(100vw - 20px)); }
  .search-results { position: fixed; top: 54px; left: 12px; right: 12px; max-height: 54dvh; }
  .map-stage .leaflet-control-attribution { font-size: 8.5px; }
}

/* ==========================================================================
   Landing responsive
   ========================================================================== */
@media (max-width: 1120px) {
  .capability-grid-v2, .trust-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); row-gap: 38px; }
  .how-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); row-gap: 34px; }
  .how-grid::before { display: none; }
  .hero-grid { gap: 38px; }
  .map-float-population { left: -12px; }
  .map-float-coverage { right: -8px; }
  .public-header-v2 .public-nav { gap: 19px; }
}
@media (max-width: 940px) {
  .lp-section { padding: 82px 0; }
  .hero-v2 { padding: 58px 0 72px; }
  .hero-grid { grid-template-columns: minmax(0, 1fr); gap: 48px; }
  .hero-copy { max-width: 720px; }
  .hero-title { max-width: 700px; }
  .hero-visual { width: min(600px, 100%); margin: 0 auto; }
  .lp-vision-grid { grid-template-columns: minmax(0, 1fr); gap: 38px; }
  .lp-vision-copy { max-width: 680px; }
  .public-header-v2 .public-secondary-link { display: none; }
  .preview-panel.is-active, .preview-panel[data-preview-panel="priorities"] { grid-template-columns: minmax(0, 1fr); }
  .preview-panel[data-preview-panel="explore"].is-active { grid-template-columns: 200px minmax(0, 1fr); }
  .mini-map { min-height: 310px; }
  .auth-v2 { grid-template-columns: minmax(0, 1fr); }
  .auth-visual { display: none; }
  .auth-panel { min-height: 100vh; padding: 38px 24px; background: radial-gradient(circle at 90% 4%, rgba(45, 212, 191, 0.11), transparent 28%), #FFFFFF; }
  .auth-mobile-brand { display: inline-flex; }
  .auth-admin-main { grid-template-columns: minmax(0, 1fr); }
}
@media (max-width: 680px) {
  .public-header-v2 { min-height: 64px; }
  .public-header-v2 .public-header-inner { width: calc(100% - 32px); min-height: 64px; gap: 10px; }
  .public-header-v2 .brand-name { font-size: 17px; }
  .public-header-v2 .public-nav { gap: 10px; }
  .public-header-v2 .public-nav-link:not(:last-of-type) { display: none; }
  .public-header-v2 .public-nav > .public-nav-link:first-of-type { display: none; }
  .public-header-v2 .action-link.action-primary { padding: 0 13px; min-height: 36px; font-size: 11.5px; border-radius: 9px; }
  .lp-section { padding: 68px 0; }
  .lp-section-inner, .hero-grid, .public-footer-v2 .public-footer-inner { width: calc(100% - 36px); }
  .lp-section-heading { margin-bottom: 34px; }
  .lp-section-heading > p { font-size: 14.5px; line-height: 1.68; }
  .lp-section h2 { font-size: 31px; }
  .hero-v2 { padding: 42px 0 58px; }
  .hero-eyebrow { font-size: 9.5px; padding: 6px 10px; letter-spacing: 0.07em; }
  .hero-title { margin-top: 21px; font-size: clamp(35px, 9.7vw, 46px); line-height: 1.075; letter-spacing: -0.043em; }
  .hero-lede { margin-top: 19px; font-size: 15.5px; line-height: 1.67; }
  .hero-actions { gap: 10px; margin-top: 25px; }
  .hero-btn { min-height: 46px; padding: 0 17px; font-size: 12.5px; flex: 1 1 auto; }
  .hero-trust { align-items: flex-start; font-size: 11px; line-height: 1.55; }
  .hero-readiness { margin-top: 26px; padding-top: 18px; }
  .hero-readiness-areas li { font-size: 10px; padding: 5px 8px; }
  .hero-grid { gap: 37px; }
  .hero-map-card { padding: 16px 14px 14px; border-radius: 22px; }
  .hero-map-card::before { border-radius: 21px; }
  .hero-map-top { gap: 8px; }
  .hero-pilot-chip { font-size: 8.5px; padding: 4px 7px; }
  .hero-map-place { font-size: 11.5px; }
  .hero-map-svg { margin-top: 1px; }
  .map-float-card { min-width: 132px; padding: 10px 11px 9px; border-radius: 12px; }
  .map-float-card span { font-size: 8px; }
  .map-float-card strong { font-size: 20px; }
  .map-float-card small { font-size: 8.5px; }
  .map-float-population { top: 78px; left: -6px; }
  .map-float-coverage { right: -5px; bottom: 68px; }
  .hero-map-bottom { gap: 8px 13px; font-size: 9px; padding-top: 3px; }
  .preview-tabs { width: 100%; justify-content: stretch; }
  .preview-tab { flex: 1; justify-content: center; padding: 10px 7px; font-size: 11px; gap: 5px; }
  .preview-tab .material-icons { font-size: 16px; }
  .preview-browser { height: 40px; }
  .browser-dots { left: 13px; gap: 4px; }
  .browser-address { max-width: calc(100% - 90px); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-size: 9px; padding: 4px 10px; }
  .preview-app { grid-template-columns: 46px minmax(0, 1fr); min-height: 0; }
  .preview-rail { padding: 14px 0; gap: 5px; }
  .preview-rail span { width: 32px; height: 32px; font-size: 18px; }
  .preview-stage { padding: 13px 11px 15px; }
  .preview-search { height: 36px; margin-bottom: 12px; padding: 0 10px; font-size: 10.5px; }
  .preview-panel.is-active, .preview-panel[data-preview-panel="explore"].is-active, .preview-panel[data-preview-panel="priorities"] { grid-template-columns: minmax(0, 1fr); gap: 11px; }
  .mini-drawer, .mini-priority, .mini-evidence, .mini-chat { padding: 15px; border-radius: 13px; }
  .mini-drawer { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 0 14px; }
  .mini-drawer-title { grid-column: 1 / -1; }
  .mini-layer { padding: 8px 0; font-size: 10px; gap: 6px; }
  .mini-layer small { font-size: 8px; }
  .mini-map { min-height: 230px; }
  .mini-score-row strong { font-size: 43px; }
  .mini-prompt-list { grid-template-columns: minmax(0, 1fr); }
  .mini-chat h3, .mini-evidence h3 { font-size: 22px; }
  .capability-grid-v2, .how-grid, .trust-grid { grid-template-columns: minmax(0, 1fr); }
  .trust-pillar { padding-left: 18px; }
  .lp-disclaimer { margin-top: 32px; font-size: 11.5px; padding: 14px; }
  .lp-vision { padding: 72px 0; }
  .lp-vision h2 { font-size: 35px; }
  .lp-vision p { font-size: 14.5px; }
  .vision-item { gap: 14px; padding: 19px 0; }
  .lp-final { padding: 4px 18px 62px; }
  .lp-final-inner { padding: 48px 21px; border-radius: 22px; }
  .lp-final-inner h2 { font-size: 32px; }
  .lp-final-inner p { font-size: 14px; }
  .lp-final-actions .hero-btn { flex: 1 1 100%; }
  .public-footer-v2 .public-footer-inner { grid-template-columns: minmax(0, 1fr); gap: 22px; padding: 0 0 8px; }
  .footer-links { gap: 14px 20px; }
  .footer-copyright { margin-top: 2px; }
  .auth-admin-topbar { padding: 0 16px; }
  .auth-admin-main { width: calc(100% - 28px); padding: 26px 0 46px; gap: 18px; }
  .auth-admin-main .auth-card-v2 { padding: 22px 17px; }
  .workspace-topbar { padding: 0 14px; }
  .workspace-content { padding: 22px 15px 40px; }
}

@media (max-width: 380px) {
  .auth-admin-main { width: calc(100% - 20px); }
  .auth-admin-main .auth-card-v2 { padding: 19px 14px; }
  .auth-admin-main .auth-account-summary { align-items: flex-start; padding: 13px; }
  .auth-account-summary > div { min-width: 0; }
  .auth-account-name, .auth-account-email { overflow-wrap: anywhere; }
  .auth-admin-main .auth-account-meta > div { flex-direction: column; align-items: flex-start; justify-content: flex-start; gap: 3px; padding: 10px 11px; }
  .auth-admin-main .auth-account-meta dd { max-width: 100%; text-align: left; overflow-wrap: anywhere; }
  .auth-admin-main .auth-user-row { flex-direction: column; align-items: flex-start; gap: 7px; padding: 10px 11px; }
  .auth-user-row > div { min-width: 0; max-width: 100%; }
  .auth-user-name, .auth-user-email { overflow-wrap: anywhere; }
  .auth-user-role { max-width: 100%; white-space: normal; }
}

@media (max-width: 1100px) {
  .data-toolbar-actions { grid-template-columns: auto minmax(180px, 220px); }
  .data-toolbar-actions > .data-upload { grid-column: 1 / -1; }
}

/* Persistent navigation on tablets and phones */
@media (max-width: 900px) {
  .workspace-sidebar { z-index: 30; box-shadow: 12px 0 34px rgba(6, 21, 40, 0.2); }
  .sidebar-scrim { position: fixed; inset: 0; z-index: 25; display: none; background: rgba(6, 21, 40, 0.42); }
  .workspace-shell.navigation-toggled .sidebar-scrim { display: block; }
  .workspace-shell.navigation-toggled .workspace-main { pointer-events: none; }
  .workspace-shell.navigation-toggled .workspace-sidebar { pointer-events: auto; }
}
@media (max-width: 760px) {
  .workspace-topbar { min-height: 56px; padding: 0 12px; gap: 8px; }
  .workspace-topbar-button { min-height: 36px; padding: 0 6px; }
  .workspace-topbar-end { gap: 6px; min-width: 0; }
  .workspace-topbar .mobile-brand { display: none !important; }
  .workspace-topbar .hmap-badge { display: none !important; }
  .workspace-topbar.hmap-topbar { flex-wrap: nowrap !important; min-height: 56px; padding: 0 12px !important; gap: 8px !important; }
  .workspace-topbar.hmap-topbar .workspace-topbar-end { width: auto !important; flex: 1; justify-content: flex-end !important; min-width: 0; gap: 8px !important; }
  .workspace-topbar .hmap-area-select { min-width: 0; max-width: 210px; width: 100%; }
  .workspace-topbar .study-area-context { max-width: 190px; font-size: 11px; text-align: right; }
  .workspace-content { padding: 20px 14px 40px; }
  .page-heading { margin-bottom: 18px; }
  .page-title { font-size: 25px; }
  .page-description { font-size: 12.5px; }
  .mobile-brand { font-size: 13.5px; }
  .hmap-kpis { grid-template-columns: repeat(2, minmax(0, 1fr)) !important; gap: 10px !important; }
  .hmap-kpi-card { min-width: 0; padding: 14px 14px 13px !important; border-radius: 14px !important; }
  .hmap-kpi-label { font-size: 9.5px !important; letter-spacing: 0.055em !important; }
  .hmap-kpi-value { font-size: clamp(21px, 6.8vw, 28px) !important; overflow-wrap: anywhere; line-height: 1.15 !important; }
  .hmap-kpi-note { font-size: 10px !important; line-height: 1.45 !important; }
  .accessibility-controls { grid-template-columns: minmax(0, 1fr); max-width: none; }
  .accessibility-controls > .quality-copy { grid-column: auto; }
  .data-toolbar { padding: 13px; margin: 8px 0 13px; }
  .data-toolbar-actions { grid-template-columns: minmax(0, 1fr); gap: 10px; }
  .data-toolbar-actions > *, .data-toolbar-actions > .quality-copy, .data-upload { grid-column: 1 / -1 !important; }
  .data-toolbar-actions > .data-secondary-button { width: 100%; }
  .data-upload .q-uploader__header-content { padding: 7px 8px 7px 12px; gap: 8px; }
  .data-upload .q-uploader__title { font-size: 12px; }
  .data-table table { min-width: 760px; }
}
@media (max-width: 640px) {
  .hb-controls { padding: 17px 15px; }
  .hb-controls .hb-filter-row { gap: 10px; }
  .hb-controls .hb-filter-row .q-field, .hb-controls .hb-filter-row:first-of-type .hb-filter-select { flex: 1 1 100%; min-width: 0; max-width: none; width: 100%; }
  .priority-sensitivity-panel { padding: 16px 15px; }
  .resource-limitations-compact .resource-limitation-item { font-size: 11px !important; }
}
@media (max-width: 360px) {
  .hmap-kpis .hmap-kpi-card:nth-child(4) .hmap-kpi-value { font-size: 16px !important; letter-spacing: -0.015em !important; line-height: 1.2 !important; overflow-wrap: break-word !important; }
}

/* Motion */
@keyframes hrBreathe { 0%, 100% { box-shadow: 0 0 0 3px rgba(94, 234, 212, 0.11); opacity: 1; } 50% { box-shadow: 0 0 0 6px rgba(94, 234, 212, 0.05); opacity: 0.8; } }
@keyframes hrLift { from { opacity: 0; transform: translateY(18px) rotateX(2deg); } to { opacity: 1; transform: none; } }
@keyframes hrDrawBoundary { to { stroke-dashoffset: 0; } }
@keyframes hrMarker { 0%, 100% { transform: scale(1); opacity: 0.95; } 50% { transform: scale(1.2); opacity: 1; } }
@keyframes hrPanelIn { from { opacity: 0; transform: translateY(5px); } to { opacity: 1; transform: none; } }
@keyframes hrPop { from { opacity: 0; transform: translateY(-5px) scale(0.985); } to { opacity: 1; transform: none; } }
@media (prefers-reduced-motion: reduce) {
  html { scroll-behavior: auto; }
  *, *::before, *::after { animation-duration: 0.001ms !important; animation-iteration-count: 1 !important; transition-duration: 0.001ms !important; }
  .hr-map-boundary { stroke-dashoffset: 0; }
  .hero-map-card { animation: none; }
}
"""

EXPERIENCE_JS = r"""
(function () {
  'use strict';
  if (window.HRUI && window.HRUI.__ready) { return; }
  var HRUI = window.HRUI = window.HRUI || {};
  HRUI.__ready = true;
  HRUI._areaContext = null;

  function readJSON(id) {
    var node = document.getElementById(id);
    if (!node) { return null; }
    try { return JSON.parse(node.textContent || '{}'); } catch (err) { return null; }
  }
  HRUI.getConfig = function () { return readJSON('hr-workspace-config') || {}; };
  function appRoot() { return document.querySelector('.hr-app'); }
  function setExpanded(panel, open) {
    document.querySelectorAll('[data-hr-panel="' + panel + '"]').forEach(function (button) {
      button.setAttribute('aria-expanded', open ? 'true' : 'false');
    });
  }
  function setContextOpen(open) {
    var root = appRoot();
    if (!root) { return; }
    root.classList.toggle('intel-open', open);
    setExpanded('intelligence', open);
    var panel = document.getElementById('context-panel');
    if (panel) {
      panel.setAttribute('aria-hidden', open ? 'false' : 'true');
      if ('inert' in panel) { panel.inert = !open; }
    }
  }
  HRUI.openAreaContext = function () {
    var area = document.getElementById('area-intel');
    var feature = document.getElementById('feature-intel');
    if (!area || !feature) { return; }
    area.hidden = false;
    feature.hidden = true;
    if (HRUI._areaContext) {
      var e = document.getElementById('context-eyebrow');
      var t = document.getElementById('context-title');
      var s = document.getElementById('context-subtitle');
      if (e) { e.textContent = HRUI._areaContext.eyebrow; }
      if (t) { t.textContent = HRUI._areaContext.title; }
      if (s) { s.textContent = HRUI._areaContext.subtitle; }
    }
  };
  HRUI.openFacility = function (index) {
    var config = HRUI.getConfig();
    var facility = (config.facilities || []).find(function (item) { return Number(item.index) === Number(index); });
    if (!facility) { return; }
    var root = appRoot();
    if (!root) { return; }
    var area = document.getElementById('area-intel');
    var feature = document.getElementById('feature-intel');
    if (!area || !feature) { return; }
    if (!feature.dataset.bound) {
      feature.querySelectorAll('[data-facility-field]').forEach(function (node) {
        var field = node.getAttribute('data-facility-field');
        var value = facility[field];
        if (field === 'latitude' || field === 'longitude') {
          value = Number(value).toFixed(4) + '°';
        } else if (field === 'facility_type') {
          value = String(value || 'unspecified').replace(/_/g, ' ').replace(/\b\w/g, function (c) { return c.toUpperCase(); });
        } else if (field === 'classification') {
          value = config.classification || 'Unclassified';
        }
        node.textContent = value == null || value === '' ? 'Not available' : String(value);
      });
      feature.dataset.bound = '1';
    }
    area.hidden = true;
    feature.hidden = false;
    var eyebrow = document.getElementById('context-eyebrow');
    var title = document.getElementById('context-title');
    var subtitle = document.getElementById('context-subtitle');
    if (eyebrow) { eyebrow.textContent = 'Facility details'; }
    if (title) { title.textContent = facility.name || 'Unnamed mapped facility'; }
    if (subtitle) { subtitle.textContent = 'Mapped location · Current study area'; }
    setContextOpen(true);
    var scroll = root.querySelector('.context-scroll');
    if (scroll) { scroll.scrollTop = 0; }
  };
  HRUI.fitMap = function (state, animate) {
    if (!state || !state.map || !state.bounds) { return; }
    var b = state.bounds;
    var root = appRoot();
    var layersOpen = root ? !root.classList.contains('layers-closed') : false;
    var intelOpen = root ? root.classList.contains('intel-open') : false;
    var left = 24, right = 24, bottom = 24;
    var width = window.innerWidth;
    if (layersOpen && width <= 1024 && width > 760) { left = Math.min(365, Math.round(width * 0.46)); }
    if (layersOpen && width <= 760) { bottom = Math.round(window.innerHeight * 0.35); }
    if (intelOpen && width > 760 && width <= 1120) { right = Math.min(380, Math.round(width * 0.36)); }
    state.map.fitBounds([[b.south, b.west], [b.north, b.east]], {
      paddingTopLeft: [left, 24], paddingBottomRight: [right, bottom], animate: animate !== false
    });
    state.fitted = true;
  };
  function activeMapState() {
    var maps = window.__hrMaps || {};
    var keys = Object.keys(maps);
    for (var i = 0; i < keys.length; i += 1) {
      if (maps[keys[i]] && maps[keys[i]].map) { return maps[keys[i]]; }
    }
    return null;
  }
  function togglePanel(name) {
    var root = appRoot();
    if (!root) { return; }
    if (name === 'layers') {
      var closed = root.classList.toggle('layers-closed');
      setExpanded('layers', !closed);
    } else if (name === 'intelligence') {
      var willOpen = !root.classList.contains('intel-open');
      if (willOpen) { HRUI.openAreaContext(); }
      setContextOpen(willOpen);
    }
  }
  function handleMapAction(action) {
    var state = activeMapState();
    var root = appRoot();
    if (action === 'legend') {
      if (!root) { return; }
      var open = root.classList.toggle('legend-open');
      document.querySelectorAll('[data-map-action="legend"]').forEach(function (b) { b.setAttribute('aria-expanded', open ? 'true' : 'false'); });
      return;
    }
    if (action === 'fullscreen' && root) {
      if (document.fullscreenElement) { document.exitFullscreen().catch(function () {}); }
      else if (root.requestFullscreen) { root.requestFullscreen().catch(function () {}); }
      return;
    }
    if (!state) { return; }
    if (action === 'zoom-in') { state.map.zoomIn(); }
    else if (action === 'zoom-out') { state.map.zoomOut(); }
    else if (action === 'reset') { state.map.setView(state.homeCenter, state.homeZoom, { animate: true }); }
    else if (action === 'locate') { HRUI.fitMap(state); }
  }
  HRUI.togglePanel = togglePanel;

  /* Preview tabs */
  function activatePreviewTab(tab) {
    var name = tab.getAttribute('data-preview-tab');
    document.querySelectorAll('[data-preview-tab]').forEach(function (button) {
      var active = button === tab;
      button.classList.toggle('is-active', active);
      button.setAttribute('aria-selected', active ? 'true' : 'false');
      button.setAttribute('tabindex', active ? '0' : '-1');
    });
    document.querySelectorAll('[data-preview-panel]').forEach(function (panel) {
      var active = panel.getAttribute('data-preview-panel') === name;
      panel.hidden = !active;
      panel.classList.toggle('is-active', active);
    });
  }
  function initPreviewTabs() {
    var tabs = Array.prototype.slice.call(document.querySelectorAll('[data-preview-tab]'));
    if (!tabs.length) { return; }
    if (!tabs[0].dataset.hrBound) {
      tabs.forEach(function (tab, index) {
        tab.dataset.hrBound = '1';
        tab.addEventListener('click', function () { activatePreviewTab(tab); });
        tab.addEventListener('keydown', function (event) {
          var next = index;
          if (event.key === 'ArrowRight') { next = (index + 1) % tabs.length; }
          else if (event.key === 'ArrowLeft') { next = (index - 1 + tabs.length) % tabs.length; }
          else if (event.key === 'Home') { next = 0; }
          else if (event.key === 'End') { next = tabs.length - 1; }
          else { return; }
          event.preventDefault();
          tabs[next].focus();
          activatePreviewTab(tabs[next]);
        });
      });
    }
  }

  /* Global search over real catalog entries and current-area facilities */
  var searchState = { results: [], active: -1, input: null, box: null };
  function iconForKind(kind) {
    if (kind === 'Facility') { return 'local_hospital'; }
    if (kind === 'Indicator') { return 'monitor_heart'; }
    if (kind === 'Analysis') { return 'insights'; }
    if (kind === 'Country') { return 'public'; }
    return 'location_on';
  }
  function closeSearch() {
    if (!searchState.box || !searchState.input) { return; }
    searchState.box.hidden = true;
    searchState.input.setAttribute('aria-expanded', 'false');
    searchState.input.removeAttribute('aria-activedescendant');
    searchState.active = -1;
  }
  function setActiveSearch(index) {
    var results = searchState.box.querySelectorAll('.search-result');
    if (!results.length) { searchState.active = -1; return; }
    var bounded = (index + results.length) % results.length;
    results.forEach(function (item, idx) { item.classList.toggle('is-active', idx === bounded); item.setAttribute('aria-selected', idx === bounded ? 'true' : 'false'); });
    searchState.active = bounded;
    searchState.input.setAttribute('aria-activedescendant', results[bounded].id);
    results[bounded].scrollIntoView({ block: 'nearest' });
  }
  function openSearchItem(item) {
    if (!item) { return; }
    closeSearch();
    if (item.action === 'facility' && item.facilityIndex != null) {
      if (searchState.input) { searchState.input.value = ''; }
      if (window.HRWorkspace && document.querySelector('.hr-app.map-center') && window.HRWorkspace.selectFacility) { window.HRWorkspace.selectFacility(item.facilityIndex); }
      else { HRUI.openFacility(item.facilityIndex); }
    } else if (item.action === 'indicator' && item.tool && window.HRWorkspace && document.querySelector('.hr-app.map-center') && window.HRWorkspace.openCondition) {
      if (searchState.input) { searchState.input.value = ''; }
      window.HRWorkspace.openCondition(item.tool, item.conditionId);
    } else if (item.action === 'tool' && item.tool) {
      if (searchState.input) { searchState.input.value = ''; }
      if (window.HRWorkspace && window.HRWorkspace.openToolFromLink) { window.HRWorkspace.openToolFromLink(item.tool); }
    } else if (item.url) {
      window.location.assign(item.url);
    }
  }
  function renderSearch() {
    if (!searchState.input || !searchState.box) { return; }
    var query = searchState.input.value.trim().toLowerCase();
    if (!query) { closeSearch(); return; }
    var config = HRUI.getConfig();
    var items = config.search || [];
    var tokens = query.split(/\s+/).filter(Boolean);
    var matched = items.filter(function (item) {
      var haystack = (String(item.label || '') + ' ' + String(item.meta || '') + ' ' + String(item.kind || '')).toLowerCase();
      return tokens.every(function (token) { return haystack.indexOf(token) !== -1; });
    });
    var order = ['Study area', 'Country', 'Facility', 'Indicator', 'Analysis'];
    matched.sort(function (a, b) { return order.indexOf(a.kind) - order.indexOf(b.kind); });
    matched = matched.slice(0, 12);
    searchState.results = matched;
    searchState.active = -1;
    searchState.box.innerHTML = '';
    if (!matched.length) {
      var empty = document.createElement('div');
      empty.className = 'search-empty';
      empty.textContent = 'No matching study areas, countries, facilities, indicators, or analyses. Try a facility name, place, or condition.';
      searchState.box.appendChild(empty);
    } else {
      var currentKind = '';
      matched.forEach(function (item, index) {
        if (item.kind !== currentKind) {
          currentKind = item.kind;
          var group = document.createElement('div');
          group.className = 'search-group-label';
          var groupLabels = { 'Study area': 'Places & study areas', 'Country': 'Countries', 'Facility': 'Facilities', 'Indicator': 'Indicators', 'Analysis': 'Analyses' };
          group.textContent = groupLabels[currentKind] || currentKind;
          searchState.box.appendChild(group);
        }
        var button = document.createElement('button');
        button.type = 'button';
        button.className = 'search-result';
        button.id = 'hr-search-option-' + index;
        button.setAttribute('role', 'option');
        button.setAttribute('aria-selected', 'false');
        button.dataset.searchIndex = String(index);
        button.tabIndex = -1;
        var icon = document.createElement('span');
        icon.className = 'search-result-icon';
        var iconText = document.createElement('span');
        iconText.className = 'material-icons';
        iconText.setAttribute('aria-hidden', 'true');
        iconText.textContent = iconForKind(item.kind);
        icon.appendChild(iconText);
        var copy = document.createElement('span');
        copy.className = 'search-result-copy';
        var strong = document.createElement('strong');
        strong.textContent = item.label || '';
        var small = document.createElement('small');
        small.textContent = item.meta || '';
        copy.appendChild(strong);
        copy.appendChild(small);
        var kind = document.createElement('span');
        kind.className = 'search-result-kind';
        kind.textContent = item.kind || '';
        button.appendChild(icon);
        button.appendChild(copy);
        button.appendChild(kind);
        button.addEventListener('click', function () { openSearchItem(item); });
        searchState.box.appendChild(button);
      });
    }
    searchState.box.hidden = false;
    searchState.input.setAttribute('aria-expanded', 'true');
  }
  function initSearch() {
    var input = document.getElementById('hr-global-search');
    var box = document.getElementById('hr-search-results');
    if (!input || !box || input.dataset.hrBound) { return; }
    input.dataset.hrBound = '1';
    searchState.input = input;
    searchState.box = box;
    input.addEventListener('input', renderSearch);
    input.addEventListener('focus', function () { if (input.value.trim()) { renderSearch(); } });
    input.addEventListener('keydown', function (event) {
      if (box.hidden) { return; }
      var count = searchState.results.length;
      if (event.key === 'ArrowDown') { event.preventDefault(); setActiveSearch(searchState.active + 1); }
      else if (event.key === 'ArrowUp') { event.preventDefault(); setActiveSearch(searchState.active - 1); }
      else if (event.key === 'Enter') {
        if (count) {
          event.preventDefault();
          openSearchItem(searchState.results[searchState.active >= 0 ? searchState.active : 0]);
        }
      } else if (event.key === 'Escape') { event.preventDefault(); closeSearch(); input.blur(); }
    });
    document.addEventListener('keydown', function (event) {
      if ((event.ctrlKey || event.metaKey) && String(event.key).toLowerCase() === 'k') {
        event.preventDefault();
        input.focus();
        input.select();
      }
    });
  }
  HRUI.initSearch = initSearch;

  function logout() {
    var cookie = document.cookie.split('; ').find(function (row) { return row.indexOf('healthreach_csrf=') === 0; });
    var csrf = cookie ? cookie.split('=').slice(1).join('=') : '';
    fetch('/api/auth/logout', {
      method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf }, body: '{}'
    }).catch(function () {}).then(function () { window.location.assign('/login'); });
  }
  document.addEventListener('click', function (event) {
    var target = event.target instanceof Element ? event.target : null;
    if (!target) { return; }
    var toggle = target.closest('[data-hr-panel]');
    if (toggle) { event.preventDefault(); togglePanel(toggle.getAttribute('data-hr-panel')); return; }
    if (target.closest('[data-context-close]')) { setContextOpen(false); return; }
    if (target.closest('[data-context-back]')) { HRUI.openAreaContext(); var scroll = appRoot() && appRoot().querySelector('.context-scroll'); if (scroll) { scroll.scrollTop = 0; } return; }
    var action = target.closest('[data-map-action]');
    if (action) { event.preventDefault(); handleMapAction(action.getAttribute('data-map-action')); return; }
    if (target.closest('[data-hr-logout]')) { event.preventDefault(); logout(); return; }
    if (searchState.input && !target.closest('.global-search')) { closeSearch(); }
    var account = target.closest('.account-menu');
    document.querySelectorAll('.account-menu[open]').forEach(function (menu) { if (menu !== account) { menu.removeAttribute('open'); } });
  });
  document.addEventListener('keydown', function (event) {
    if (event.key === 'Escape') {
      document.querySelectorAll('.workspace-shell.navigation-toggled').forEach(function (shell) {
        if (window.innerWidth <= 900) {
          var closeButton = shell.querySelector('.sidebar-close-button');
          if (closeButton) closeButton.click();
        }
      });
      var root = appRoot();
      if (root && root.classList.contains('legend-open')) {
        root.classList.remove('legend-open');
        document.querySelectorAll('[data-map-action="legend"]').forEach(function (b) { b.setAttribute('aria-expanded', 'false'); });
      }
      document.querySelectorAll('.account-menu[open]').forEach(function (menu) { menu.removeAttribute('open'); });
      closeSearch();
    }
  });

  function syncWorkspaceNav(shell) {
    var isMobile = window.innerWidth <= 900;
    var open = isMobile && shell.classList.contains('navigation-toggled');
    var wasOpen = shell.dataset.navOpen === '1';
    var sidebar = shell.querySelector('.workspace-sidebar:not(.legacy-sidebar)');
    var main = shell.querySelector('.workspace-main');
    var menu = shell.querySelector('.workspace-topbar-button');
    if (sidebar) {
      sidebar.inert = isMobile && !open;
      sidebar.setAttribute('aria-hidden', isMobile && !open ? 'true' : 'false');
    }
    if (main) main.inert = open;
    if (menu) menu.setAttribute('aria-expanded', open ? 'true' : 'false');
    shell.dataset.navOpen = open ? '1' : '0';
    if (open && !wasOpen) {
      window.requestAnimationFrame(function () {
        var first = shell.querySelector('.workspace-sidebar:not(.legacy-sidebar) .workspace-nav-link-active, .workspace-sidebar:not(.legacy-sidebar) .workspace-nav-link');
        if (first) first.focus({ preventScroll: true });
      });
    } else if (!open && wasOpen && menu) {
      menu.focus({ preventScroll: true });
    }
  }
  function initWorkspaceNav() {
    document.querySelectorAll('.workspace-shell').forEach(function (shell) {
      if (!shell.dataset.navObserved) {
        shell.dataset.navObserved = '1';
        var menu = shell.querySelector('.workspace-topbar-button');
        if (menu) {
          menu.setAttribute('aria-controls', 'workspace-sidebar');
          menu.setAttribute('aria-expanded', 'false');
        }
        new MutationObserver(function () { syncWorkspaceNav(shell); }).observe(shell, {
          attributes: true, attributeFilter: ['class']
        });
      }
      syncWorkspaceNav(shell);
    });
  }
  window.addEventListener('resize', function () {
    document.querySelectorAll('.workspace-shell').forEach(syncWorkspaceNav);
  });

  function initMapWorkspace() {
    var root = appRoot();
    if (!root) { return; }
    var area = document.getElementById('area-intel');
    if (area) {
      HRUI._areaContext = {
        eyebrow: (document.getElementById('context-eyebrow') || {}).textContent || 'Health intelligence',
        title: (document.getElementById('context-title') || {}).textContent || '',
        subtitle: (document.getElementById('context-subtitle') || {}).textContent || ''
      };
    }
    var panel = document.getElementById('context-panel');
    if (panel) {
      panel.setAttribute('aria-hidden', 'true');
      if ('inert' in panel) { panel.inert = true; }
    }
    if (!root.classList.contains('map-center') && window.innerWidth <= 1024 && !root.dataset.layersUserToggled) {
      root.classList.add('layers-closed');
      setExpanded('layers', false);
    }
    var state = activeMapState();
    if (state && !state.fitted) { window.setTimeout(function () { HRUI.fitMap(state, false); }, 180); }
  }
  function initAll() {
    initPreviewTabs();
    initSearch();
    initWorkspaceNav();
    initMapWorkspace();
  }
  if (document.readyState === 'loading') { document.addEventListener('DOMContentLoaded', initAll); }
  else { window.setTimeout(initAll, 0); }
})();
"""
