"""Shared visual tokens and responsive styles for HealthReach."""

from nicegui import ui


def apply_theme() -> None:
    """Apply the product design tokens and page layout styles."""
    ui.colors(
        primary="#0F766E",
        secondary="#134E4A",
        accent="#2563EB",
        dark="#0F172A",
        positive="#15803D",
        warning="#D97706",
        negative="#DC2626",
        info="#2563EB",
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
            .study-area-selector { max-width: 132px; }
            .workspace-content { padding: 24px 16px 36px; }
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
          }
          @media (max-width: 420px) {
            .priority-kpis { grid-template-columns: 1fr; }
            .priority-map { height: 360px; }
            .priority-component-row, .priority-quality-row {
              align-items: flex-start;
              flex-direction: column;
              gap: 3px;
            }
            .priority-component-value, .priority-quality-value { text-align: left; }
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
