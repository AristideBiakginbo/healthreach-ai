# Copilot instructions

- This repository is a Python 3.12 modular monolith using FastAPI and NiceGUI.
- Follow `docs/design-system.md` for all UI work in every phase. Keep the
  interface concise, accessible, data-honest, and consistent with its tokens.
- Preserve the international, country-independent architecture. Do not
  hardcode a country, region, administrative hierarchy, currency, timezone,
  boundary, or planning assumption into reusable business logic.
- Use ISO 3166 country identifiers and the `StudyArea` configuration model.
  Keep country-specific source configuration separate from reusable analysis.
- Support independent study areas and custom boundaries. Do not mark a
  country or region operational unless its relevant datasets are validated.
- Treat provider names as candidates until the specific product, license,
  provenance, geographic coverage, and quality are verified. Never assume
  complete or equivalent data coverage across countries.
- Keep English as the default and prepare user-facing copy for localization;
  use locale-aware number/date formatting when those values are introduced.
  Do not add localization infrastructure prematurely; avoid assumptions that
  prevent right-to-left layouts.
- Keep Phase 1.1 limited to product UI and reusable architecture contracts.
  Do not implement a future data pipeline or imply that unavailable analysis,
  optimization, simulation, authentication, or AI-agent features work.
- Do not fabricate statistics, health outcomes, data sources, or impact
  results. Distinguish synthetic examples from real sourced data.
- Never add credentials, personal health information, or large raw datasets.
- Keep Python code typed and maintainable; add focused tests for changed
  behavior and preserve the 90% Python source-line threshold.
- Use the existing Ruff, Pytest, and Mypy configuration and update directly
  related documentation when needed.
- In Phase 2, every provider is a candidate until a specific product, license,
  provenance, coverage, and quality are verified for the selected study area.
- Keep real and synthetic datasets physically and logically separate. Persist
  study-area and catalog metadata below `data/metadata/` and processed outputs
  below `data/processed/<study-area-id>/`. Never expose absolute local paths.
