"""Shared visual theme for HealthReach AI."""

from nicegui import ui


def apply_theme() -> None:
    """Apply the shared responsive palette and layout styles."""
    ui.add_head_html(
        """
        <style>
          :root {
            --hr-primary: #0D9488;
            --hr-dark-green: #064E3B;
            --hr-blue: #2563EB;
            --hr-background: #F8FAFC;
            --hr-text: #0F172A;
            --hr-warning: #F59E0B;
            --hr-error: #DC2626;
            --hr-muted: #64748B;
            --hr-border: #E2E8F0;
          }
          body, .q-page {
            background: var(--hr-background);
            color: var(--hr-text);
            font-family: Inter, ui-sans-serif, system-ui, -apple-system,
              BlinkMacSystemFont, "Segoe UI", sans-serif;
          }
          .site-header {
            width: 100%;
            border-bottom: 1px solid var(--hr-border);
            background: rgba(255, 255, 255, 0.94);
          }
          .header-inner, .page-shell, .footer-inner {
            width: min(1120px, calc(100% - 40px));
            margin: 0 auto;
          }
          .header-inner {
            min-height: 76px;
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 24px;
          }
          .brand-lockup, .site-nav {
            display: flex;
            align-items: center;
            gap: 12px;
          }
          .brand-mark {
            color: var(--hr-primary);
            font-size: 30px;
          }
          .brand-name {
            color: var(--hr-dark-green);
            font-size: 18px;
            font-weight: 750;
            letter-spacing: -0.035em;
          }
          .nav-link {
            color: #475569;
            font-size: 14px;
            font-weight: 600;
            text-decoration: none;
            padding: 9px 12px;
            border-radius: 999px;
          }
          .nav-link:hover, .nav-link-active {
            color: var(--hr-dark-green);
            background: #CCFBF1;
          }
          .page-shell {
            padding: 54px 0 72px;
          }
          .hero-grid {
            display: grid;
            grid-template-columns: minmax(0, 1.08fr) minmax(300px, 0.92fr);
            gap: 56px;
            align-items: center;
            padding: 34px 0 72px;
          }
          .eyebrow {
            color: var(--hr-primary);
            font-size: 12px;
            font-weight: 800;
            letter-spacing: 0.12em;
            text-transform: uppercase;
          }
          .hero-title {
            max-width: 680px;
            margin-top: 16px;
            color: var(--hr-dark-green);
            font-size: clamp(42px, 6vw, 68px);
            font-weight: 780;
            letter-spacing: -0.065em;
            line-height: 1.02;
          }
          .hero-copy {
            max-width: 580px;
            margin-top: 22px;
            color: #475569;
            font-size: 18px;
            line-height: 1.7;
          }
          .hero-actions {
            display: flex;
            flex-wrap: wrap;
            gap: 12px;
            margin-top: 28px;
          }
          .button-primary, .button-secondary {
            display: inline-flex;
            align-items: center;
            justify-content: center;
            min-height: 46px;
            padding: 0 18px;
            border-radius: 10px;
            font-size: 14px;
            font-weight: 700;
            text-decoration: none;
            transition: transform 120ms ease, box-shadow 120ms ease;
          }
          .button-primary {
            color: white;
            background: var(--hr-primary);
            box-shadow: 0 8px 18px rgba(13, 148, 136, 0.18);
          }
          .button-secondary {
            color: var(--hr-dark-green);
            background: white;
            border: 1px solid var(--hr-border);
          }
          .button-primary:hover, .button-secondary:hover {
            transform: translateY(-1px);
          }
          .phase-note {
            margin-top: 18px;
            color: var(--hr-muted);
            font-size: 12px;
            line-height: 1.6;
          }
          .planning-card {
            padding: 28px;
            border: 1px solid var(--hr-border);
            border-radius: 22px;
            background: white;
            box-shadow: 0 18px 50px rgba(15, 23, 42, 0.07);
          }
          .planning-card-title {
            color: var(--hr-dark-green);
            font-size: 18px;
            font-weight: 750;
          }
          .planning-card-copy {
            margin-top: 6px;
            color: var(--hr-muted);
            font-size: 13px;
            line-height: 1.6;
          }
          .step-row {
            display: grid;
            grid-template-columns: 38px minmax(0, 1fr) auto;
            align-items: center;
            gap: 12px;
            padding: 17px 0;
            border-bottom: 1px solid #F1F5F9;
          }
          .step-row:last-child {
            border-bottom: 0;
            padding-bottom: 0;
          }
          .step-number {
            display: grid;
            width: 34px;
            height: 34px;
            place-items: center;
            border-radius: 11px;
            color: var(--hr-primary);
            background: #CCFBF1;
            font-size: 12px;
            font-weight: 800;
          }
          .step-title {
            color: var(--hr-text);
            font-size: 13px;
            font-weight: 700;
          }
          .step-copy {
            margin-top: 3px;
            color: var(--hr-muted);
            font-size: 12px;
            line-height: 1.45;
          }
          .status-pill {
            padding: 5px 8px;
            border-radius: 999px;
            color: #475569;
            background: #F1F5F9;
            font-size: 10px;
            font-weight: 750;
            white-space: nowrap;
          }
          .content-section {
            padding: 42px 0;
            border-top: 1px solid var(--hr-border);
          }
          .section-heading {
            max-width: 680px;
            gap: 10px;
            margin-bottom: 24px;
          }
          .section-title {
            color: var(--hr-dark-green);
            font-size: clamp(27px, 4vw, 38px);
            font-weight: 760;
            letter-spacing: -0.045em;
            line-height: 1.12;
          }
          .section-copy {
            color: #475569;
            font-size: 15px;
            line-height: 1.7;
          }
          .feature-grid {
            display: grid;
            grid-template-columns: repeat(3, minmax(0, 1fr));
            gap: 16px;
          }
          .feature-card, .status-card {
            width: 100%;
            padding: 22px;
            border: 1px solid var(--hr-border);
            border-radius: 16px;
            background: white;
            box-shadow: none;
          }
          .feature-icon {
            color: var(--hr-primary);
            font-size: 26px;
          }
          .feature-title {
            margin-top: 14px;
            color: var(--hr-dark-green);
            font-size: 16px;
            font-weight: 750;
          }
          .feature-copy {
            margin-top: 8px;
            color: var(--hr-muted);
            font-size: 13px;
            line-height: 1.65;
          }
          .notice-panel {
            display: flex;
            align-items: flex-start;
            gap: 14px;
            margin-top: 24px;
            padding: 18px;
            border: 1px solid #99F6E4;
            border-radius: 14px;
            background: #F0FDFA;
          }
          .notice-icon {
            color: var(--hr-primary);
            font-size: 22px;
          }
          .notice-title {
            color: var(--hr-dark-green);
            font-size: 14px;
            font-weight: 750;
          }
          .notice-copy {
            margin-top: 4px;
            color: #475569;
            font-size: 13px;
            line-height: 1.6;
          }
          .status-banner {
            padding: 22px;
            border: 1px solid #99F6E4;
            border-radius: 16px;
            background: #F0FDFA;
          }
          .status-banner-title {
            color: var(--hr-dark-green);
            font-size: 17px;
            font-weight: 750;
          }
          .status-banner-copy {
            margin-top: 6px;
            color: #475569;
            font-size: 13px;
            line-height: 1.65;
          }
          .status-list {
            display: grid;
            grid-template-columns: repeat(2, minmax(0, 1fr));
            gap: 14px;
          }
          .status-card-title {
            color: var(--hr-dark-green);
            font-size: 15px;
            font-weight: 750;
          }
          .status-card-copy {
            margin-top: 7px;
            color: var(--hr-muted);
            font-size: 13px;
            line-height: 1.6;
          }
          .status-card-state {
            margin-top: 12px;
            color: var(--hr-primary);
            font-size: 11px;
            font-weight: 800;
            letter-spacing: 0.07em;
            text-transform: uppercase;
          }
          .footer-inner {
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 18px;
            padding: 24px 0;
            border-top: 1px solid var(--hr-border);
            color: var(--hr-muted);
            font-size: 12px;
          }
          .footer-link {
            color: var(--hr-dark-green);
            text-decoration: none;
            font-weight: 650;
          }
          .environment-value {
            color: var(--hr-text);
            font-weight: 700;
          }
          @media (max-width: 760px) {
            .header-inner, .page-shell, .footer-inner {
              width: min(100% - 32px, 560px);
            }
            .header-inner {
              min-height: 68px;
            }
            .site-nav {
              gap: 2px;
            }
            .nav-link {
              padding: 8px;
              font-size: 12px;
            }
            .hero-grid {
              grid-template-columns: 1fr;
              gap: 30px;
              padding: 22px 0 48px;
            }
            .page-shell {
              padding-top: 30px;
            }
            .feature-grid, .status-list {
              grid-template-columns: 1fr;
            }
            .footer-inner {
              align-items: flex-start;
              flex-direction: column;
            }
          }
          @media (prefers-reduced-motion: reduce) {
            *, *::before, *::after {
              scroll-behavior: auto !important;
              transition-duration: 0.01ms !important;
            }
          }
        </style>
        """
    )
