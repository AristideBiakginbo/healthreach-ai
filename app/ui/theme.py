"""Shared visual tokens and responsive styles for HealthReach."""

from nicegui import ui

from app.ui.experience import EXPERIENCE_CSS, EXPERIENCE_JS
from app.ui.workspace_assets import WORKSPACE_CSS, WORKSPACE_JS


def apply_theme() -> None:
    """Apply the product design tokens and page layout styles."""
    ui.colors(
        primary="#0F6E8C",
        secondary="#0B2545",
        accent="#0D9488",
        dark="#0B1F3A",
        positive="#0F8A65",
        warning="#C77700",
        negative="#BF3B33",
        info="#0F6E8C",
    )
    ui.add_head_html(
        """
        <style>
          :root {
            color-scheme: light;
            --hr-primary: #0F766E;
            --hr-primary-hover: #115E59;
            --hr-deep-teal: #134E4A;
            --hr-background: #F8FAFC;
            --hr-surface: #FFFFFF;
            --hr-text: #0F172A;
            --hr-secondary: #64748B;
            --hr-border: #E2E8F0;
            --hr-success: #15803D;
            --hr-warning: #D97706;
            --hr-warning-text: #9A4D00;
            --hr-danger: #DC2626;
            --hr-info: #2563EB;
            --hr-space-1: 4px;
            --hr-space-2: 8px;
            --hr-space-3: 12px;
            --hr-space-4: 16px;
            --hr-space-6: 24px;
            --hr-space-8: 32px;
            --hr-radius-sm: 6px;
            --hr-radius-md: 8px;
          }
          *, *::before, *::after { box-sizing: border-box; }
          body, .q-page {
            margin: 0;
            background: var(--hr-background);
            color: var(--hr-text);
            font-family: Inter, ui-sans-serif, system-ui, -apple-system,
              BlinkMacSystemFont, "Segoe UI", sans-serif;
            font-size: 14px;
            line-height: 1.5;
          }
          .nicegui-content {
            width: 100%;
            min-height: 100vh;
            align-items: stretch;
            padding: 0;
          }
          a, button { font: inherit; }
          :focus-visible {
            outline: 3px solid var(--hr-info) !important;
            outline-offset: 2px !important;
          }
          .q-btn:focus-visible, a:focus-visible {
            outline: 3px solid var(--hr-info) !important;
            outline-offset: 2px !important;
            box-shadow: 0 0 0 2px var(--hr-surface),
              0 0 0 4px var(--hr-info) !important;
          }
          .public-header {
            min-height: 64px;
            border-bottom: 1px solid var(--hr-border);
            background: var(--hr-surface);
          }
          .public-header-inner, .landing-main, .public-footer-inner,
          .diagnostics-main {
            width: min(1120px, calc(100% - 40px));
            margin: 0 auto;
          }
          .public-header-inner {
            min-height: 64px;
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: var(--hr-space-6);
          }
          .brand-lockup {
            display: inline-flex;
            align-items: center;
            gap: var(--hr-space-2);
            color: var(--hr-deep-teal);
            text-decoration: none;
            white-space: nowrap;
          }
          .brand-mark { color: var(--hr-primary); font-size: 22px; }
          .brand-name {
            font-size: 16px;
            font-weight: 700;
            letter-spacing: -0.025em;
          }
          .public-nav, .public-actions, .workspace-topbar,
          .workspace-topbar-start, .workspace-topbar-end {
            display: flex;
            align-items: center;
          }
          .public-nav { gap: var(--hr-space-4); }
          .public-actions { gap: var(--hr-space-3); }
          .text-link, .public-nav-link {
            color: var(--hr-secondary);
            text-decoration: none;
            font-size: 13px;
            font-weight: 600;
          }
          .text-link:hover, .public-nav-link:hover { color: var(--hr-primary-hover); }
          .action-link {
            display: inline-flex;
            min-height: 36px;
            align-items: center;
            justify-content: center;
            padding: 0 14px;
            border: 1px solid transparent;
            border-radius: var(--hr-radius-sm);
            font-size: 13px;
            font-weight: 650;
            line-height: 1.2;
            text-decoration: none;
            white-space: nowrap;
            cursor: pointer;
          }
          .action-primary { color: #FFFFFF; background: var(--hr-primary); }
          .action-primary:hover { color: #FFFFFF; background: var(--hr-primary-hover); }
          .action-secondary {
            color: var(--hr-text);
            border-color: var(--hr-border);
            background: var(--hr-surface);
          }
          .action-secondary:hover { border-color: #CBD5E1; background: #F8FAFC; }
          .landing-main { padding: 54px 0 48px; }
          .landing-hero {
            display: grid;
            grid-template-columns: minmax(0, 1.15fr) minmax(250px, 0.85fr);
            gap: 48px;
            align-items: center;
            padding: 18px 0 56px;
          }
          .landing-tagline {
            color: var(--hr-primary);
            font-size: 12px;
            font-weight: 650;
            letter-spacing: 0.01em;
          }
          .landing-title {
            max-width: 620px;
            margin: 12px 0 0;
            color: var(--hr-deep-teal);
            font-size: clamp(30px, 3vw, 36px);
            font-weight: 680;
            letter-spacing: -0.055em;
            line-height: 1.08;
          }
          .landing-copy {
            max-width: 560px;
            margin-top: 16px;
            color: var(--hr-secondary);
            font-size: 15px;
            line-height: 1.65;
          }
          .landing-cta { margin-top: 22px; }
          .landing-note {
            margin-top: 12px;
            color: var(--hr-secondary);
            font-size: 12px;
          }
          .scope-panel {
            padding: 0 0 0 22px;
            border-left: 1px solid var(--hr-border);
          }
          .scope-heading, .section-kicker {
            color: var(--hr-secondary);
            font-size: 11px;
            font-weight: 700;
            letter-spacing: 0.08em;
            text-transform: uppercase;
          }
          .scope-item {
            display: grid;
            grid-template-columns: 24px minmax(0, 1fr);
            gap: 10px;
            padding: 14px 0;
            border-bottom: 1px solid var(--hr-border);
          }
          .scope-item:last-child { border-bottom: 0; }
          .scope-icon { color: var(--hr-primary); font-size: 18px; }
          .scope-title {
            color: var(--hr-text);
            font-size: 14px;
            font-weight: 650;
          }
          .scope-copy {
            margin-top: 2px;
            color: var(--hr-secondary);
            font-size: 12px;
            line-height: 1.5;
          }
          .capabilities-section {
            padding: 28px 0 24px;
            border-top: 1px solid var(--hr-border);
          }
          .section-heading-row {
            display: flex;
            align-items: baseline;
            justify-content: space-between;
            gap: var(--hr-space-4);
            margin-bottom: 18px;
          }
          .section-heading {
            margin: 0;
            color: var(--hr-deep-teal);
            font-size: 18px;
            font-weight: 650;
            letter-spacing: -0.02em;
          }
          .section-context {
            color: var(--hr-secondary);
            font-size: 12px;
          }
          .capability-grid {
            display: grid;
            grid-template-columns: repeat(3, minmax(0, 1fr));
            gap: 24px;
          }
          .capability-item {
            padding-top: 14px;
            border-top: 1px solid var(--hr-border);
          }
          .capability-title {
            color: var(--hr-text);
            font-size: 14px;
            font-weight: 650;
          }
          .capability-copy {
            margin-top: 5px;
            color: var(--hr-secondary);
            font-size: 12px;
            line-height: 1.55;
          }
          .public-footer { border-top: 1px solid var(--hr-border); background: #FFFFFF; }
          .public-footer-inner {
            min-height: 58px;
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 16px;
            color: var(--hr-secondary);
            font-size: 12px;
          }

          .workspace-shell {
            display: flex;
            width: 100%;
            align-self: stretch;
            min-height: 100vh;
            background: var(--hr-background);
          }
          .workspace-sidebar {
            z-index: 20;
            display: flex;
            width: 244px;
            min-width: 244px;
            flex-direction: column;
            border-right: 1px solid var(--hr-border);
            background: var(--hr-surface);
            transition: width 120ms ease, min-width 120ms ease;
          }
          .workspace-sidebar-brand {
            min-height: 62px;
            display: flex;
            align-items: center;
            justify-content: space-between;
            padding: 0 20px;
            border-bottom: 1px solid var(--hr-border);
          }
          .sidebar-close-button { display: none; color: #334155 !important; }
          .workspace-sidebar-content {
            display: flex;
            flex: 1;
            flex-direction: column;
            gap: 20px;
            padding: 18px 10px;
          }
          .workspace-nav-group { display: flex; flex-direction: column; gap: 3px; }
          .workspace-nav-heading {
            padding: 0 10px 6px;
            color: var(--hr-secondary);
            font-size: 10px;
            font-weight: 700;
            letter-spacing: 0.08em;
            text-transform: uppercase;
          }
          .workspace-nav-link, .workspace-nav-disabled {
            display: flex;
            min-height: 36px;
            align-items: center;
            gap: 10px;
            padding: 0 10px;
            border-radius: var(--hr-radius-sm);
            font-size: 13px;
            text-decoration: none;
          }
          .workspace-nav-link { color: #334155; font-weight: 550; }
          .workspace-nav-link:hover { background: #F1F5F9; }
          .workspace-nav-link-active {
            color: var(--hr-deep-teal);
            background: #F0FDFA;
            font-weight: 650;
          }
          .workspace-nav-disabled { color: var(--hr-secondary); }
          .workspace-nav-icon { color: currentColor; font-size: 18px; }
          .workspace-nav-label { flex: 1; white-space: nowrap; }
          .workspace-nav-state {
            color: var(--hr-secondary);
            font-size: 10px;
            white-space: nowrap;
          }
          .workspace-shell.navigation-toggled .workspace-sidebar {
            width: 72px;
            min-width: 72px;
          }
          .workspace-shell.navigation-toggled .workspace-sidebar-brand {
            justify-content: center;
            padding: 0;
          }
          .workspace-shell.navigation-toggled .workspace-sidebar .brand-name,
          .workspace-shell.navigation-toggled .workspace-nav-heading,
          .workspace-shell.navigation-toggled .workspace-nav-label,
          .workspace-shell.navigation-toggled .workspace-nav-state { display: none; }
          .workspace-shell.navigation-toggled .workspace-nav-link,
          .workspace-shell.navigation-toggled .workspace-nav-disabled {
            justify-content: center;
            padding: 0;
          }
          .workspace-main {
            min-width: 0;
            flex: 1;
          }
          .workspace-topbar {
            min-height: 62px;
            justify-content: space-between;
            gap: 12px;
            padding: 0 24px;
            border-bottom: 1px solid var(--hr-border);
            background: var(--hr-surface);
          }
          .workspace-topbar-start, .workspace-topbar-end { gap: 12px; }
          .workspace-topbar-button {
            min-height: 34px;
            padding: 0 8px;
            color: #334155 !important;
            background: transparent !important;
            font-size: 12px;
          }
          .mobile-brand { display: none; }
          .breadcrumbs {
            display: flex;
            align-items: center;
            gap: 7px;
            color: var(--hr-secondary);
            font-size: 12px;
          }
          .breadcrumb-current { color: var(--hr-text); font-weight: 600; }
          .study-area-context {
            max-width: 260px;
            color: var(--hr-secondary);
            font-size: 12px;
            line-height: 1.4;
            overflow-wrap: anywhere;
          }
          .study-area-selector {
            min-height: 34px;
            color: var(--hr-secondary) !important;
            border: 1px solid var(--hr-border);
            border-radius: var(--hr-radius-sm);
            background: #FFFFFF !important;
            font-size: 12px;
            opacity: 1 !important;
            box-shadow: none !important;
          }
          .workspace-topbar .q-btn.study-area-selector {
            color: var(--hr-secondary) !important;
            background: #FFFFFF !important;
          }
          .workspace-content {
            width: min(1080px, 100%);
            margin: 0 auto;
            padding: 28px 32px 48px;
          }
          .page-heading { margin-bottom: 22px; }
          .page-title {
            margin: 0;
            color: var(--hr-text);
            font-size: 26px;
            font-weight: 650;
            letter-spacing: -0.035em;
            line-height: 1.25;
          }
          .page-description {
            margin-top: 5px;
            color: var(--hr-secondary);
            font-size: 13px;
            line-height: 1.55;
          }
          .empty-state {
            display: flex;
            min-height: 196px;
            flex-direction: column;
            align-items: center;
            justify-content: center;
            padding: 24px;
            border: 1px solid var(--hr-border);
            border-radius: var(--hr-radius-md);
            background: var(--hr-surface);
            text-align: center;
          }
          .empty-state-icon { color: #94A3B8; font-size: 26px; }
          .empty-state-title {
            margin-top: 10px;
            color: var(--hr-text);
            font-size: 16px;
            font-weight: 650;
          }
          .empty-state-copy {
            max-width: 440px;
            margin-top: 4px;
            color: var(--hr-secondary);
            font-size: 13px;
            line-height: 1.55;
          }
          .workspace-area-summary, .workspace-overview-panel,
          .workspace-overview-section {
            margin-top: 16px;
            padding: 18px;
            border: 1px solid var(--hr-border);
            border-radius: var(--hr-radius-md);
            background: var(--hr-surface);
          }
          .workspace-area-summary { margin-top: 0; }
          .workspace-area-heading { display: flex; align-items: center; gap: 12px; }
          .workspace-area-icon { color: var(--hr-primary); font-size: 26px; }
          .workspace-area-title {
            color: var(--hr-text);
            font-size: 19px;
            font-weight: 650;
          }
          .workspace-area-id {
            color: var(--hr-secondary);
            font-size: 12px;
            overflow-wrap: anywhere;
          }
          .workspace-overview-heading {
            margin-bottom: 10px;
            color: var(--hr-text);
            font-size: 15px;
            font-weight: 650;
          }
          .workspace-overview-copy {
            margin-top: 8px;
            color: var(--hr-secondary);
            font-size: 12px;
            line-height: 1.55;
          }
          .workspace-module-grid {
            display: grid;
            grid-template-columns: repeat(4, minmax(0, 1fr));
            gap: 12px;
          }
          .workspace-module-link {
            display: flex;
            min-height: 104px;
            flex-direction: column;
            gap: 6px;
            padding: 14px;
            border: 1px solid var(--hr-border);
            border-radius: var(--hr-radius-sm);
            color: inherit;
            text-decoration: none;
          }
          .workspace-module-link:hover {
            border-color: var(--hr-primary);
            background: #F8FAFC;
          }
          .workspace-module-title {
            color: var(--hr-deep-teal);
            font-size: 13px;
            font-weight: 650;
          }
          .workspace-module-copy {
            color: var(--hr-secondary);
            font-size: 11px;
            line-height: 1.45;
          }
          .diagnostics-header {
            min-height: 58px;
            border-bottom: 1px solid var(--hr-border);
            background: var(--hr-surface);
          }
          .diagnostics-header-inner {
            width: min(1120px, calc(100% - 40px));
            min-height: 58px;
            display: flex;
            align-items: center;
            justify-content: space-between;
            margin: 0 auto;
          }
          .diagnostics-main { padding: 36px 0 56px; }
          .diagnostics-table {
            overflow: hidden;
            border: 1px solid var(--hr-border);
            border-radius: var(--hr-radius-md);
            background: var(--hr-surface);
          }
          .diagnostics-row {
            display: grid;
            grid-template-columns: minmax(180px, 0.8fr) minmax(0, 2fr) auto;
            align-items: start;
            gap: 18px;
            padding: 14px 16px;
            border-bottom: 1px solid var(--hr-border);
          }
          .diagnostics-row:last-child { border-bottom: 0; }
          .diagnostics-label { color: var(--hr-text); font-size: 13px; font-weight: 600; }
          .diagnostics-copy { color: var(--hr-secondary); font-size: 12px; line-height: 1.5; }
          .diagnostics-state {
            color: var(--hr-secondary);
            font-size: 11px;
            font-weight: 650;
            white-space: nowrap;
          }
          .diagnostics-state-available { color: var(--hr-success); }
          .diagnostics-state-planned { color: var(--hr-warning-text); }
          .diagnostics-actions { display: flex; gap: 12px; margin-top: 18px; }
          .tabular-nums { font-variant-numeric: tabular-nums; }
          .data-study-selector {
            min-width: 170px;
            max-width: 220px;
          }
          .data-toolbar {
            display: flex;
            align-items: center;
            justify-content: space-between;
            margin-bottom: 12px;
          }
          .data-toolbar-actions {
            align-items: center;
            gap: 10px;
          }
          .data-import-context { margin: 8px 0; }
          .action-primary-button {
            min-height: 36px;
            color: #FFFFFF !important;
            border-radius: var(--hr-radius-sm);
            background: var(--hr-primary) !important;
            font-size: 13px;
          }
          .action-primary-button:hover {
            background: var(--hr-primary-hover) !important;
          }
          .data-upload {
            min-height: 36px;
          }
          .data-upload .q-btn {
            min-height: 36px;
            color: var(--hr-text) !important;
            border: 1px solid var(--hr-border);
            border-radius: var(--hr-radius-sm);
            background: var(--hr-surface) !important;
          }
          .data-table {
            width: 100%;
            border: 1px solid var(--hr-border);
            border-radius: var(--hr-radius-md);
            background: var(--hr-surface);
          }
          .data-table .q-table__card,
          .data-table .q-table {
            background: var(--hr-surface);
          }
          .data-table th {
            color: var(--hr-secondary);
            font-size: 11px;
            font-weight: 700;
          }
          .data-table td {
            color: var(--hr-text);
            font-size: 12px;
            font-variant-numeric: tabular-nums;
          }
          .quality-panel {
            margin-top: 16px;
            border: 1px solid var(--hr-border);
            border-radius: var(--hr-radius-md);
            background: var(--hr-surface);
          }
          .quality-heading {
            padding: 12px 14px;
            border-bottom: 1px solid var(--hr-border);
            color: var(--hr-text);
            font-size: 14px;
            font-weight: 650;
          }
          .quality-row {
            display: grid;
            grid-template-columns: minmax(180px, 0.7fr) minmax(0, 1.3fr);
            gap: 12px;
            padding: 10px 14px;
            border-bottom: 1px solid var(--hr-border);
          }
          .quality-row:last-child { border-bottom: 0; }
          .quality-dataset {
            color: var(--hr-text);
            font-size: 12px;
            font-weight: 600;
          }
          .quality-copy {
            color: var(--hr-secondary);
            font-size: 12px;
          }
          .quality-panel > .quality-copy { display: block; padding: 12px 14px; }
          .accessibility-content { max-width: 1180px; }
          .accessibility-study-context, .accessibility-analysis-context,
          .accessibility-pending, .priority-study-context {
            display: block;
            margin: 8px 0;
            color: var(--hr-secondary);
            font-size: 12px;
            line-height: 1.5;
          }
          .accessibility-pending {
            padding-left: 9px;
            border-left: 2px solid var(--hr-warning);
          }
          .accessibility-kpis {
            display: grid;
            grid-template-columns: repeat(4, minmax(0, 1fr));
            gap: 8px;
            margin-bottom: 12px;
          }
          .accessibility-kpi {
            min-height: 72px;
            padding: 12px 14px;
            border: 1px solid var(--hr-border);
            border-radius: var(--hr-radius-md);
            background: var(--hr-surface);
          }
          .accessibility-kpi-value {
            margin-top: 4px;
            color: var(--hr-text);
            font-size: 26px;
            font-weight: 650;
            line-height: 1.1;
            font-variant-numeric: tabular-nums;
          }
          .accessibility-layout {
            display: grid;
            grid-template-columns: minmax(0, 2fr) minmax(260px, 0.8fr);
            gap: 12px;
          }
          .accessibility-map {
            width: 100%;
            height: 470px;
            border: 1px solid var(--hr-border);
            border-radius: var(--hr-radius-md);
          }
          .priority-content { max-width: 1440px; }
          .priority-controls {
            display: flex;
            flex-wrap: wrap;
            align-items: flex-end;
            gap: 12px;
            margin: 0 0 16px;
          }
          .priority-threshold { min-width: 190px; }
          .priority-kpis {
            display: grid;
            grid-template-columns: repeat(4, minmax(0, 1fr));
            gap: 8px;
            margin-bottom: 12px;
          }
          .priority-kpi, .priority-map-panel, .priority-components-panel,
          .priority-sensitivity-panel, .priority-notice {
            min-width: 0;
            padding: 14px;
            border: 1px solid var(--hr-border);
            border-radius: var(--hr-radius-md);
            background: var(--hr-surface);
          }
          .priority-kpi-value {
            margin-top: 4px;
            color: var(--hr-deep-teal);
            font-size: 24px;
            font-weight: 650;
            line-height: 1.15;
            font-variant-numeric: tabular-nums;
            overflow-wrap: anywhere;
          }
          .priority-kpi-note {
            margin-top: 5px;
            color: var(--hr-secondary);
            font-size: 11px;
            line-height: 1.4;
          }
          .priority-workspace {
            display: grid;
            grid-template-columns: minmax(0, 1.8fr) minmax(260px, 0.8fr);
            align-items: start;
            gap: 12px;
          }
          .priority-map-panel { grid-row: span 2; }
          .priority-map {
            width: 100%;
            height: 540px;
            margin-top: 10px;
            border: 1px solid var(--hr-border);
            border-radius: var(--hr-radius-md);
          }
          .priority-legend {
            display: flex;
            flex-wrap: wrap;
            gap: 4px 12px;
            margin-top: 10px;
          }
          .priority-legend-item {
            align-items: center;
            gap: 5px;
          }
          .priority-legend-swatch {
            width: 11px;
            height: 11px;
            border: 1px solid rgba(15, 23, 42, 0.16);
            border-radius: 2px;
          }
          .priority-component-row, .priority-quality-row {
            display: flex;
            justify-content: space-between;
            gap: 12px;
            padding: 9px 0;
            border-bottom: 1px solid var(--hr-border);
          }
          .priority-component-label {
            color: var(--hr-text);
            font-size: 12px;
          }
          .priority-component-value, .priority-quality-value {
            color: var(--hr-text);
            font-size: 12px;
            font-variant-numeric: tabular-nums;
            text-align: right;
          }
          .priority-reconciliation, .priority-notice-copy {
            margin-top: 10px;
            color: var(--hr-secondary);
            font-size: 12px;
          }
          .priority-sensitivity-panel { margin-top: 12px; }
          .priority-chart { width: 100%; height: 290px; }
          .priority-detail-grid {
            display: grid;
            grid-template-columns: repeat(2, minmax(0, 1fr));
            align-items: start;
            gap: 12px;
            margin-top: 12px;
          }
          .priority-quality-panel, .priority-method-panel { min-width: 0; }
          .priority-method-copy {
            display: block;
            padding: 8px 12px;
            border-bottom: 1px solid var(--hr-border);
            color: var(--hr-secondary);
            font-size: 12px;
          }
          .resource-planning-content { max-width: 1280px; }
          .resource-input-panel, .resource-scenario-panel,
          .resource-saved-solution-panel, .resource-results-section,
          .resource-map-panel, .resource-limitations {
            min-width: 0;
            margin-bottom: 12px;
            padding: 16px;
            border: 1px solid var(--hr-border);
            border-radius: var(--hr-radius-md);
            background: var(--hr-surface);
          }
          .resource-section-heading {
            margin: 0 0 6px;
            color: var(--hr-text);
            font-size: 16px;
            font-weight: 650;
            letter-spacing: -0.015em;
          }
          .resource-subheading {
            margin: 0 0 8px;
            color: var(--hr-text);
            font-size: 13px;
            font-weight: 650;
          }
          .resource-supporting-copy {
            color: var(--hr-secondary);
            font-size: 12px;
            line-height: 1.5;
          }
          .resource-input-grid, .resource-scenario-controls {
            display: grid;
            grid-template-columns: repeat(2, minmax(0, 1fr));
            align-items: start;
            gap: 12px;
            margin-top: 12px;
          }
          .resource-control { width: 100%; min-width: 0; }
          .resource-provenance {
            margin-top: 14px;
            padding-top: 12px;
            border-top: 1px solid var(--hr-border);
          }
          .resource-provenance-copy {
            display: block;
            margin-top: 8px;
            color: var(--hr-text);
            font-size: 12px;
            line-height: 1.7;
            overflow-wrap: anywhere;
            white-space: pre-line;
          }
          .resource-scenario-controls > .resource-supporting-copy {
            grid-column: 1 / -1;
          }
          .resource-actions, .resource-saved-solution-controls {
            display: flex;
            flex-wrap: wrap;
            align-items: center;
            gap: 10px;
            margin-top: 14px;
          }
          .resource-secondary-button {
            min-height: 36px;
            color: var(--hr-text) !important;
            border-color: var(--hr-border) !important;
            border-radius: var(--hr-radius-sm);
            background: var(--hr-surface) !important;
            font-size: 13px;
          }
          .resource-status-text, .resource-error {
            display: block;
            margin-top: 10px;
            color: var(--hr-secondary);
            font-size: 12px;
            line-height: 1.5;
          }
          .resource-error { color: var(--hr-danger); }
          .resource-solution-id-input { width: min(440px, 100%); }
          .resource-results-container { width: 100%; gap: 0; }
          .resource-results-section { margin-bottom: 12px; }
          .resource-results-header {
            display: flex;
            align-items: flex-start;
            justify-content: space-between;
            gap: 16px;
            margin-bottom: 14px;
          }
          .resource-status {
            flex: 0 0 auto;
            padding: 4px 8px;
            border: 1px solid #BBF7D0;
            border-radius: var(--hr-radius-sm);
            color: var(--hr-success);
            background: #F0FDF4;
            font-size: 11px;
            font-weight: 650;
          }
          .resource-result-grid {
            display: grid;
            grid-template-columns: repeat(4, minmax(0, 1fr));
            gap: 8px;
          }
          .resource-result-card {
            min-width: 0;
            padding: 12px;
            border: 1px solid var(--hr-border);
            border-radius: var(--hr-radius-sm);
            background: #FFFFFF;
          }
          .resource-result-value {
            display: block;
            margin-top: 6px;
            color: var(--hr-deep-teal);
            font-size: 22px;
            font-weight: 650;
            font-variant-numeric: tabular-nums;
            line-height: 1.2;
            overflow-wrap: anywhere;
          }
          .resource-result-note {
            margin-top: 5px;
            color: var(--hr-secondary);
            font-size: 11px;
            line-height: 1.4;
          }
          .resource-coverage-summary, .resource-selected-sites {
            margin-top: 14px;
            padding-top: 12px;
            border-top: 1px solid var(--hr-border);
          }
          .resource-coverage-row, .resource-meta-row, .resource-site-row {
            display: flex;
            flex-wrap: wrap;
            justify-content: space-between;
            gap: 6px 16px;
            padding: 7px 0;
            border-bottom: 1px solid #F1F5F9;
          }
          .resource-coverage-value, .resource-meta-value {
            color: var(--hr-text);
            font-size: 12px;
            font-variant-numeric: tabular-nums;
            overflow-wrap: anywhere;
          }
          .resource-scenario-meta {
            display: grid;
            grid-template-columns: repeat(2, minmax(0, 1fr));
            gap: 0 16px;
            margin-top: 12px;
            padding-top: 8px;
            border-top: 1px solid var(--hr-border);
          }
          .resource-map { width: 100%; height: 480px; margin-top: 12px; }
          .resource-map-legend {
            display: flex;
            flex-wrap: wrap;
            gap: 8px 16px;
            margin-top: 10px;
          }
          .resource-legend-item { align-items: center; gap: 7px; }
          .resource-legend-boundary {
            width: 16px;
            height: 12px;
            border: 2px solid var(--hr-deep-teal);
            background: #F0FDFA;
          }
          .resource-legend-facility, .resource-legend-candidate {
            width: 12px;
            height: 12px;
            border: 1px solid #FFFFFF;
            border-radius: 50%;
            box-shadow: 0 0 0 1px var(--hr-border);
          }
          .resource-legend-facility { background: var(--hr-info); }
          .resource-legend-candidate { background: var(--hr-warning); }
          .resource-map-note {
            display: block;
            margin-top: 8px;
            color: var(--hr-secondary);
            font-size: 11px;
            line-height: 1.45;
          }
          .resource-limitations { margin-top: 12px; }
          .resource-limitation-item {
            margin: 7px 0 0;
            padding-left: 12px;
            border-left: 2px solid var(--hr-border);
            color: var(--hr-secondary);
            font-size: 12px;
            line-height: 1.5;
          }
          .hmap-content { max-width: 1480px; }
          .hmap-area-select { min-width: 220px; max-width: 300px; }
          .hmap-badge {
            display: inline-flex;
            align-items: center;
            border-radius: var(--hr-radius-sm);
            padding: 2px 8px;
            font-size: 11px;
            font-weight: 600;
            white-space: nowrap;
            border: 1px solid transparent;
          }
          .hmap-badge-ok {
            background: #ECFDF5;
            color: var(--hr-success);
            border-color: #BBF7D0;
          }
          .hmap-badge-warn {
            background: #FFFBEB;
            color: var(--hr-warning-text);
            border-color: #FDE68A;
          }
          .hmap-badge-danger {
            background: #FEF2F2;
            color: var(--hr-danger);
            border-color: #FECACA;
          }
          .hmap-badge-muted {
            background: #F1F5F9;
            color: var(--hr-secondary);
            border-color: var(--hr-border);
          }
          .hmap-banner-warn, .hmap-banner-danger, .hmap-inline-warn {
            display: flex;
            align-items: flex-start;
            gap: 8px;
            border-radius: var(--hr-radius-md);
            padding: 10px 14px;
            font-size: 13px;
            margin-bottom: var(--hr-space-4);
          }
          .hmap-banner-warn, .hmap-inline-warn {
            background: #FFFBEB;
            color: var(--hr-warning-text);
            border: 1px solid #FDE68A;
          }
          .hmap-inline-warn {
            margin-top: 8px;
            margin-bottom: 8px;
            font-size: 12px;
            padding: 8px 10px;
          }
          .hmap-banner-danger {
            background: #FEF2F2;
            color: var(--hr-danger);
            border: 1px solid #FECACA;
          }
          .hmap-kpis {
            display: grid;
            grid-template-columns: repeat(4, minmax(0, 1fr));
            gap: var(--hr-space-3);
            margin-bottom: var(--hr-space-4);
          }
          .hmap-kpi-card {
            background: var(--hr-surface);
            border: 1px solid var(--hr-border);
            border-radius: var(--hr-radius-md);
            padding: 12px 16px;
            display: flex;
            flex-direction: column;
            gap: 2px;
          }
          .hmap-kpi-label { font-size: 12px; font-weight: 600; color: var(--hr-secondary); }
          .hmap-kpi-value {
            font-size: 26px;
            font-weight: 700;
            color: var(--hr-text);
            font-variant-numeric: tabular-nums;
            line-height: 1.2;
          }
          .hmap-kpi-note { font-size: 11px; color: var(--hr-secondary); }
          .hmap-workspace {
            display: grid;
            grid-template-columns: 330px minmax(0, 1fr);
            gap: var(--hr-space-4);
            align-items: start;
          }
          .hmap-sidebar {
            display: flex;
            flex-direction: column;
            gap: var(--hr-space-3);
            min-width: 0;
          }
          .hmap-map-column {
            display: flex;
            flex-direction: column;
            gap: var(--hr-space-4);
            min-width: 0;
          }
          .hmap-map-card {
            background: var(--hr-surface);
            border: 1px solid var(--hr-border);
            border-radius: var(--hr-radius-md);
            padding: 8px;
            min-width: 0;
          }
          .hmap-leaflet {
            width: 100%;
            height: 600px;
            position: relative;
            border-radius: var(--hr-radius-sm);
            z-index: 1;
          }
          .hmap-panel {
            background: var(--hr-surface);
            border: 1px solid var(--hr-border);
            border-radius: var(--hr-radius-md);
            padding: 14px 16px;
            display: flex;
            flex-direction: column;
            gap: 8px;
          }
          .hmap-panel-heading {
            font-size: 15px;
            font-weight: 650;
            color: var(--hr-deep-teal);
            margin: 0;
          }
          .hmap-supporting-copy { font-size: 12px; color: var(--hr-secondary); margin: 0; }
          .hmap-layer-row {
            border-top: 1px solid var(--hr-border);
            padding-top: 8px;
            display: flex;
            flex-direction: column;
            gap: 2px;
          }
          .hmap-layer-row:first-of-type { border-top: none; padding-top: 0; }
          .hmap-layer-header {
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 8px;
          }
          .hmap-layer-checkbox { font-size: 13px; color: var(--hr-text); min-width: 0; }
          .hmap-layer-meta {
            font-size: 11px;
            color: var(--hr-text);
            font-variant-numeric: tabular-nums;
            padding-left: 28px;
          }
          .hmap-layer-note { font-size: 11px; color: var(--hr-secondary); padding-left: 28px; }
          .hmap-legend-group {
            border-top: 1px solid var(--hr-border);
            padding-top: 8px;
          }
          .hmap-legend-group:first-of-type { border-top: none; padding-top: 0; }
          .hmap-legend-title {
            font-size: 12px;
            font-weight: 600;
            color: var(--hr-text);
            margin-bottom: 4px;
          }
          .hmap-legend-items { display: flex; flex-wrap: wrap; gap: 6px 12px; }
          .hmap-legend-item { display: inline-flex; align-items: center; gap: 6px; }
          .hmap-legend-label { font-size: 11px; color: var(--hr-secondary); }
          .hmap-swatch {
            width: 12px;
            height: 12px;
            border-radius: 3px;
            border: 1px solid rgba(15, 23, 42, 0.15);
            flex-shrink: 0;
          }
          .hmap-swatch-boundary {
            width: 14px;
            height: 10px;
            border-radius: 2px;
            border: 2px solid #134E4A;
            background: rgba(19, 78, 74, 0.08);
            flex-shrink: 0;
          }
          .hmap-swatch-circle {
            width: 10px;
            height: 10px;
            border-radius: 50%;
            border: 1.5px solid #FFFFFF;
            box-shadow: 0 0 0 1px rgba(15, 23, 42, 0.25);
            flex-shrink: 0;
          }
          .hmap-swatch-candidate {
            width: 12px;
            height: 12px;
            border-radius: 50%;
            border: 2px dashed #78350F;
            flex-shrink: 0;
          }
          .hmap-detail-grid {
            display: grid;
            grid-template-columns: repeat(2, minmax(0, 1fr));
            gap: var(--hr-space-4);
          }
          .hmap-prov-row {
            display: flex;
            justify-content: space-between;
            gap: 12px;
            border-top: 1px solid var(--hr-border);
            padding-top: 6px;
            font-size: 12px;
          }
          .hmap-prov-row:first-of-type { border-top: none; padding-top: 0; }
          .hmap-prov-label { color: var(--hr-secondary); font-weight: 500; flex-shrink: 0; }
          .hmap-prov-value { color: var(--hr-text); text-align: right; word-break: break-word; }
          .hmap-limitation-item { font-size: 12px; color: var(--hr-secondary); margin: 0; }
          .hb-badge-info {
            background: #EFF6FF;
            color: var(--hr-info);
            border-color: #BFDBFE;
          }
          .hb-banner-info {
            display: flex;
            align-items: flex-start;
            gap: 10px;
            border-radius: var(--hr-radius-md);
            padding: 12px 14px;
            font-size: 13px;
            margin-bottom: var(--hr-space-4);
            background: #F0FDFA;
            color: var(--hr-deep-teal);
            border: 1px solid #99F6E4;
          }
          .hb-banner-body { display: flex; flex-direction: column; gap: 4px; }
          .hb-banner-title { font-weight: 600; font-size: 13px; }
          .hb-banner-copy { font-size: 12px; color: var(--hr-text); }
          .hb-controls { margin-bottom: var(--hr-space-4); gap: 12px; }
          .hb-level-tabs { display: flex; flex-wrap: wrap; gap: 8px; }
          .hb-tab-link {
            display: inline-flex;
            align-items: center;
            padding: 6px 14px;
            border-radius: var(--hr-radius-sm);
            border: 1px solid var(--hr-border);
            background: var(--hr-background);
            color: var(--hr-text);
            text-decoration: none;
            font-size: 13px;
            font-weight: 600;
          }
          .hb-tab-link:hover { border-color: var(--hr-primary); color: var(--hr-primary); }
          .hb-tab-active {
            background: var(--hr-primary);
            border-color: var(--hr-primary);
            color: #FFFFFF !important;
          }
          .hb-filter-row { display: flex; flex-wrap: wrap; gap: 12px; }
          .hb-filter-select { min-width: 220px; max-width: 300px; }
          .hb-card-grid {
            display: grid;
            grid-template-columns: repeat(2, minmax(0, 1fr));
            gap: var(--hr-space-4);
            margin-bottom: var(--hr-space-4);
          }
          .hb-card {
            background: var(--hr-surface);
            border: 1px solid var(--hr-border);
            border-radius: var(--hr-radius-md);
            padding: 16px;
            display: flex;
            flex-direction: column;
            gap: 10px;
          }
          .hb-card-header {
            display: flex;
            justify-content: space-between;
            align-items: flex-start;
            gap: 10px;
          }
          .hb-card-title-group { display: flex; flex-direction: column; gap: 2px; min-width: 0; }
          .hb-card-title { font-size: 15px; font-weight: 650; color: var(--hr-deep-teal); }
          .hb-card-subtitle { font-size: 12px; color: var(--hr-secondary); }
          .hb-card-badges { display: flex; flex-wrap: wrap; gap: 6px; justify-content: flex-end; }
          .hb-card-metric-row { display: flex; align-items: baseline; gap: 8px; }
          .hb-card-value {
            font-size: 28px;
            font-weight: 700;
            color: var(--hr-text);
            font-variant-numeric: tabular-nums;
            line-height: 1.15;
          }
          .hb-card-unit { font-size: 13px; color: var(--hr-secondary); }
          .hb-card-definition { font-size: 12px; color: var(--hr-text); }
          .hb-meta-grid {
            display: flex;
            flex-direction: column;
            gap: 5px;
            border-top: 1px solid var(--hr-border);
            padding-top: 8px;
          }
          .hb-meta-item {
            display: flex;
            justify-content: space-between;
            gap: 12px;
            font-size: 12px;
          }
          .hb-meta-label { color: var(--hr-secondary); font-weight: 500; flex-shrink: 0; }
          .hb-meta-value { color: var(--hr-text); text-align: right; word-break: break-word; }
          .hb-card-notes {
            border-top: 1px solid var(--hr-border);
            padding-top: 8px;
            display: flex;
            flex-direction: column;
            gap: 3px;
          }
          .hb-card-note { font-size: 11px; color: var(--hr-secondary); }
          .hr-secondary-disclosure {
            margin-top: 8px;
            border: 1px solid var(--hr-border);
            border-radius: var(--hr-radius-sm);
            background: var(--hr-surface-muted);
            overflow: hidden;
          }
          .hr-secondary-disclosure .q-expansion-item__container {
            font-size: 12px;
          }
          .hr-map-tile-state {
            position: absolute;
            top: 72px;
            left: 50%;
            transform: translateX(-50%);
            width: max-content;
            z-index: 890;
            display: none;
            align-items: flex-start;
            gap: 8px;
            max-width: min(460px, calc(100% - 104px));
            padding: 9px 12px;
            border: 1px solid #E7D09A;
            border-radius: 12px;
            background: rgba(255, 248, 230, 0.96);
            color: #704511;
            box-shadow: 0 8px 22px rgba(8, 31, 55, 0.12);
            font-size: 11.5px;
            line-height: 1.5;
          }
          .hr-map-tile-state.visible { display: flex; }
          .hr-map-tile-state .material-icons {
            flex: none; margin-top: 1px; font-size: 18px; color: #B7791F;
          }
          .hr-map-tile-state strong { font-weight: 750; color: #5E3706; }
          .hr-map-tile-loading {
            position: absolute;
            top: 18px;
            left: 50%;
            transform: translateX(-50%);
            z-index: 895;
            display: none;
            align-items: center;
            gap: 8px;
            padding: 8px 13px;
            border: 1px solid rgba(151, 198, 216, 0.2);
            border-radius: 999px;
            background: rgba(11, 37, 69, 0.9);
            color: #EFF9FC;
            box-shadow: 0 8px 22px rgba(8, 31, 55, 0.18);
            font-size: 10.5px;
            font-weight: 600;
            white-space: nowrap;
          }
          .hr-map-tile-loading.visible { display: inline-flex; }
          .hr-map-loading-spinner {
            width: 13px;
            height: 13px;
            border: 2px solid rgba(173, 232, 228, 0.3);
            border-top-color: #7DE8DD;
            border-radius: 50%;
            animation: hr-map-spin 700ms linear infinite;
          }
          @keyframes hr-map-spin { to { transform: rotate(360deg); } }
          .hb-trend-panel { margin-bottom: var(--hr-space-4); }
          .hb-trend-summary { font-size: 13px; font-weight: 600; color: var(--hr-text); }
          .hb-trend-grid {
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(110px, 1fr));
            gap: 8px;
          }
          .hb-trend-year { font-size: 11px; font-weight: 600; color: var(--hr-secondary); }
          .hb-trend-val {
            font-size: 15px;
            font-weight: 700;
            color: var(--hr-text);
            font-variant-numeric: tabular-nums;
          }
          .hb-trend-ui { font-size: 11px; color: var(--hr-secondary); }
          .hb-limitations { margin-top: var(--hr-space-2); }
          .hb-example-btn {
            width: 100%;
            text-align: left;
            font-size: 12px;
            color: var(--hr-deep-teal);
            border: 1px solid var(--hr-border);
            border-radius: var(--hr-radius-sm);
            padding: 8px 10px;
            text-transform: none;
            line-height: 1.35;
          }
          .hb-chat-panel { min-height: 320px; gap: 12px; }
          .hb-msg-user, .hb-msg-agent {
            border-radius: var(--hr-radius-md);
            padding: 10px 14px;
            display: flex;
            flex-direction: column;
            gap: 4px;
          }
          .hb-msg-user {
            background: #F0FDFA;
            border: 1px solid #99F6E4;
            align-self: flex-end;
            max-width: 88%;
          }
          .hb-msg-agent {
            background: var(--hr-background);
            border: 1px solid var(--hr-border);
            align-self: flex-start;
            max-width: 100%;
          }
          .hb-msg-role { font-size: 11px; font-weight: 700; color: var(--hr-deep-teal); }
          .hb-msg-text { font-size: 13px; color: var(--hr-text); white-space: pre-wrap; }
          .hb-msg-meta { font-size: 11px; color: var(--hr-secondary); }
          @media (max-width: 900px) {
            .public-header-inner, .landing-main, .public-footer-inner,
            .diagnostics-main, .diagnostics-header-inner {
              width: min(100% - 32px, 620px);
            }
            .public-header-inner { gap: 12px; }
            .public-nav { gap: 8px; }
            .public-secondary-link { display: none; }
            .landing-main { padding-top: 32px; }
            .landing-hero { grid-template-columns: 1fr; gap: 28px; padding: 8px 0 38px; }
            .landing-title { font-size: clamp(30px, 8vw, 34px); }
            .scope-panel { padding-left: 14px; }
            .capability-grid { grid-template-columns: 1fr; gap: 14px; }
            .capabilities-section { padding-top: 22px; }
            .public-footer-inner { min-height: 54px; }
            .workspace-sidebar {
              position: fixed;
              inset: 0 auto 0 0;
              width: 260px;
              min-width: 260px;
              transform: translateX(-100%);
              box-shadow: 8px 0 24px rgba(15, 23, 42, 0.08);
            }
            .sidebar-close-button { display: inline-flex; }
            .workspace-shell.navigation-toggled .workspace-sidebar {
              width: 260px;
              min-width: 260px;
              transform: translateX(0);
            }
            .workspace-shell.navigation-toggled .workspace-sidebar .brand-name,
            .workspace-shell.navigation-toggled .workspace-nav-heading,
            .workspace-shell.navigation-toggled .workspace-nav-label,
            .workspace-shell.navigation-toggled .workspace-nav-state { display: initial; }
            .workspace-shell.navigation-toggled .workspace-sidebar-brand {
              justify-content: flex-start;
              padding: 0 20px;
            }
            .workspace-shell.navigation-toggled .workspace-nav-heading { display: block; }
            .workspace-shell.navigation-toggled .workspace-nav-link,
            .workspace-shell.navigation-toggled .workspace-nav-disabled {
              justify-content: flex-start;
              padding: 0 10px;
            }
            .workspace-topbar { min-height: 58px; padding: 0 16px; }
            .workspace-topbar-start, .workspace-topbar-end { gap: 8px; }
            .workspace-topbar-start .breadcrumbs { display: none; }
            .mobile-brand { display: inline; color: var(--hr-deep-teal); font-weight: 650; }
            .study-area-context { max-width: 132px; }
            .workspace-content { padding: 24px 16px 36px; }
            .workspace-module-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
            .page-title { font-size: 24px; }
            .diagnostics-main { padding-top: 26px; }
            .diagnostics-row { grid-template-columns: 1fr auto; gap: 4px 12px; }
            .diagnostics-copy { grid-column: 1 / -1; grid-row: 2; }
            .diagnostics-state { grid-column: 2; grid-row: 1; }
            .data-study-selector { min-width: 128px; max-width: 150px; }
            .data-toolbar, .data-toolbar-actions { align-items: stretch; }
            .data-toolbar-actions { width: 100%; flex-direction: column; }
            .data-toolbar-actions .q-btn,
            .data-upload { width: 100%; }
            .data-table { overflow-x: auto; }
            .quality-row { grid-template-columns: 1fr; gap: 4px; }
            .accessibility-kpis { grid-template-columns: repeat(2, minmax(0, 1fr)); }
            .accessibility-layout { grid-template-columns: 1fr; }
            .accessibility-map { height: 360px; }
            .priority-kpis { grid-template-columns: repeat(2, minmax(0, 1fr)); }
            .priority-workspace, .priority-detail-grid { grid-template-columns: 1fr; }
            .priority-map-panel { grid-row: auto; }
            .priority-map { height: 430px; }
            .priority-chart { height: 270px; }
            .resource-result-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
            .resource-map { height: 400px; }
            .hmap-kpis { grid-template-columns: repeat(2, minmax(0, 1fr)); }
            .hmap-workspace, .hmap-detail-grid { grid-template-columns: 1fr; }
            .hmap-leaflet { height: 440px; }
            .hmap-topbar {
              flex-wrap: wrap;
              padding-top: 8px;
              padding-bottom: 8px;
              gap: 8px;
            }
            .hmap-topbar .workspace-topbar-end {
              width: 100%;
              justify-content: space-between;
              gap: 8px;
              min-width: 0;
            }
            .hmap-area-select { min-width: 0; max-width: 240px; flex: 1 1 auto; }
            .hb-card-grid { grid-template-columns: 1fr; }
            .hb-filter-select { min-width: 0; max-width: 100%; width: 100%; }
            .priority-chart { height: 320px; }
            .priority-sensitivity-panel {
              padding: 14px 10px 10px;
            }
            .hb-meta-grid {
              gap: 8px;
              padding: 10px 4px 4px;
            }
            .hb-meta-item {
              align-items: flex-start;
              font-size: 13px;
              line-height: 1.45;
            }
            .hb-meta-label {
              max-width: 42%;
            }
            .hb-meta-value {
              max-width: 58%;
            }
            .hr-secondary-disclosure .q-expansion__content {
              font-size: 13px;
              line-height: 1.5;
            }
            .hb-card-title {
              font-size: 16px;
              line-height: 1.35;
            }
            .hb-card-subtitle {
              font-size: 12.5px;
              line-height: 1.45;
            }
            .hb-card-note,
            .hmap-limitation-item,
            .hb-card-definition {
              font-size: 12.5px;
              line-height: 1.55;
            }
          }
          .auth-page {
            min-height: 100vh;
            display: grid;
            place-items: center;
            padding: 24px;
            background: var(--hr-surface-muted);
          }
          .auth-card {
            width: min(420px, 100%);
            display: grid;
            gap: 16px;
            padding: 32px;
            border: 1px solid var(--hr-border);
            border-radius: 16px;
            background: #fff;
            box-shadow: 0 16px 40px rgba(15, 23, 42, 0.10);
          }
          .auth-brand { color: var(--hr-primary); font-weight: 800; letter-spacing: 0.08em; }
          .auth-title { color: var(--hr-text); font-size: 28px; font-weight: 800; }
          .auth-copy { color: var(--hr-text-muted); line-height: 1.55; }
          .auth-field { width: 100%; }
          .auth-error { color: #b91c1c; min-height: 20px; }
          .auth-submit { width: 100%; }
          @media (max-width: 420px) {
            .workspace-module-grid { grid-template-columns: 1fr; }
            .workspace-area-summary, .workspace-overview-panel,
            .workspace-overview-section { padding: 14px; }
            .priority-kpis { grid-template-columns: 1fr; }
            .priority-map { height: 360px; }
            .priority-component-row, .priority-quality-row {
              align-items: flex-start;
              flex-direction: column;
              gap: 3px;
            }
            .priority-component-value, .priority-quality-value { text-align: left; }
            .resource-input-grid, .resource-scenario-controls,
            .resource-scenario-meta { grid-template-columns: 1fr; }
            .resource-result-grid { grid-template-columns: 1fr; }
            .resource-results-header { align-items: flex-start; flex-direction: column; }
            .resource-map { height: 340px; }
            .hmap-kpis { grid-template-columns: 1fr; }
            .hmap-leaflet { height: 340px; }
            .hmap-area-select { max-width: 210px; }
            .hmap-prov-row { flex-direction: column; gap: 2px; }
            .hmap-prov-value { text-align: left; }
            .hb-meta-item { flex-direction: column; gap: 2px; }
            .hb-meta-value { text-align: left; }
            .hb-card-header { flex-direction: column; }
            .hb-card-badges { justify-content: flex-start; }
          }
          @media (prefers-reduced-motion: reduce) {
            *, *::before, *::after {
              scroll-behavior: auto !important;
              transition: none !important;
            }
          }
        </style>
        """
    )
    ui.add_head_html(f"<style>{EXPERIENCE_CSS}</style>")
    ui.add_head_html(f"<script>{EXPERIENCE_JS}</script>")
    ui.add_head_html(f"<style>{WORKSPACE_CSS}</style>")
    ui.add_head_html(f"<script>{WORKSPACE_JS}</script>")
