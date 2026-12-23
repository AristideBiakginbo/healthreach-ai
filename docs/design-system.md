# HealthReach design system

## Brand identity

- Official project name: **HealthReach AI**.
- Product-facing name: **HealthReach**.
- Tagline: **Bring healthcare closer to everyone.**
- Use the tagline primarily on the public landing page. In the product, lead
  with the task and study-area context. AI is a capability, not the visual
  identity.
- The product is international. Do not use a country, region, flag, or
  country-specific terminology as a default visual or content assumption.

## Design principles

- Build a restrained, professional workspace for public agencies, NGOs,
  healthcare planners, and institutional decision-makers.
- Prioritize information hierarchy, map-ready workspace structure, and
  traceable data context over marketing or decoration.
- Use real values only when supported by validated data. Do not create sample
  KPIs, maps, rankings, coverage claims, or charts that look operational.
- Keep public product positioning separate from the application workspace and
  from technical diagnostics.
- Derive study-area and dataset availability from the persisted registry and
  catalog. Distinguish real and synthetic records, and never equate catalog
  validation with operational facility status or service capacity.

## Color tokens

| Token | Value | Use |
| --- | --- | --- |
| Primary | `#0F766E` | Primary actions and restrained emphasis |
| Primary hover | `#115E59` | Hover state for primary actions |
| Deep teal | `#134E4A` | Brand and prominent headings |
| Background | `#F8FAFC` | Application canvas |
| Surface | `#FFFFFF` | Navigation, controls, and content surfaces |
| Primary text | `#0F172A` | Main copy |
| Secondary text | `#64748B` | Supporting labels and descriptions |
| Border | `#E2E8F0` | Dividers and control boundaries |
| Success | `#15803D` | Confirmed available or healthy states |
| Warning | `#D97706` | Planned or cautionary states |
| Danger | `#DC2626` | Errors or destructive actions |
| Information | `#2563EB` | Informational states and keyboard focus |

Use semantic colors for their meaning, not as decoration. Status must always
include text or an accessible label in addition to color.

## Typography

Use Inter when available, with a system sans-serif fallback. Keep weights
restrained and line height readable.

| Role | Size |
| --- | --- |
| Workspace page heading | 24–28 px |
| Section heading | 16–18 px |
| Body | 13–14 px |
| Secondary label | 11–12 px |
| KPI value, when real KPIs exist | 26–32 px |

Use tabular numerals for numerical indicators. Do not add KPIs until validated
data and clear definitions exist. Do not enlarge workspace headings to create
marketing emphasis.

## Spacing and shape

Use a consistent 4, 8, 12, 16, 24, and 32 px spacing scale. Prefer 6–8 px
corner radii and subtle 1 px borders. Use shadows sparingly. Align content to
the shared page grid; do not add gradients, glow, glass effects, or unnecessary
motion.

## Layout conventions

- Public landing pages use concise navigation, one primary action, short
  product positioning, a compact capability overview, and a minimal footer.
- The product workspace uses a collapsible left navigation, compact top bar,
  breadcrumb where useful, a consistent page heading, contextual controls,
  and a responsive main area.
- The Overview page is the selected area's territorial context: show only
  catalog-backed readiness and classification, validated persisted map layers,
  and concise navigation to implemented modules. Keep detailed analytics on
  their own pages.
- The study-area selector must remain clearly unavailable until at least one
  study area and its required data are validated.
- Keep planned navigation visibly and accessibly disabled; do not link to
  nonexistent pages.
- Future analytical workspaces may combine a large map with compact KPI rows,
  filters, tables, charts, side panels, and scenario comparisons. Add these
  only when their data and behavior exist.
- Keep technical status and diagnostics outside primary product navigation.
- Avoid horizontal overflow at desktop, tablet, and mobile widths.

## Component conventions

Reuse shared page headers, navigation, buttons, empty states, and status
presentation. Use primary actions for the main task and secondary actions for
alternatives. Keep controls labeled and focusable.

Implement a filter bar, KPI display, data table, loading/error state, dialog,
tooltip, or notification only when a current workflow needs it. Do not create
placeholder abstractions or pretend data components.

The Data Explorer uses one compact page header, a study-area selector, concise
pipeline actions, a table for persisted datasets, and a separate quality panel.
Show provenance and availability values from the catalog. Use explicit
“Unavailable,” “Not loaded,” “Failed,” or “Validated” states instead of fake
metrics or progress indicators.

## Accessibility

- Provide semantic headings and navigation landmarks.
- Maintain readable contrast and a clearly visible keyboard focus ring.
- Give icon-only controls descriptive accessible names; hide purely
  decorative icons from assistive technology.
- Use `aria-current` for the active page and `aria-disabled` for unavailable
  navigation.
- Do not rely on color alone to convey status.
- Respect `prefers-reduced-motion`.
- Verify keyboard navigation and narrow-screen usability when components
  change.

## Copywriting and internationalization

- English is the default product language. Keep user-facing copy in shared
  copy/constants where it is reused; keep page-specific wording concise.
- Prefer short, action-oriented labels such as “Open workspace” and “No
  datasets available.”
- Use neutral terms such as “study area,” “administrative region,” and
  “accessibility threshold”; avoid country-specific terminology in shared
  interfaces.
- Prepare future values for locale-aware number and date formatting. Avoid
  hardcoded date, number, distance, or currency formatting.
- Keep layout direction-aware so future right-to-left languages are possible;
  do not introduce a localization framework until translations are in scope.

## Anti-patterns

- Fabricated statistics, fake maps, fake study areas, or unvalidated country
  availability.
- Generic AI, robot, brain, chatbot, or hackathon-template visual motifs.
- Excessive cards, nested cards, rounded pills, marketing paragraphs, badges,
  animations, or decorative gradients.
- Broken links or active navigation for unavailable functionality.
- Development terminology in the main planner workspace.
- Country-specific assumptions embedded in reusable configuration or
  analytical logic.
