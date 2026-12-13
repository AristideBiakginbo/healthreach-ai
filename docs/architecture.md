# Architecture

## Phase 1 foundation

HealthReach AI is a Python 3.12 modular monolith. One FastAPI application
serves both the API and NiceGUI interface in the same process. This keeps the
initial deployment simple while leaving room for clear capability boundaries
as the product grows.

```text
app/
  main.py                 FastAPI application, NiceGUI registration, runner
  config.py               Environment-based settings
  api/
    health.py             Liveness route
    schemas.py            Typed API response
  ui/
    pages.py              Landing and technical status pages
    components.py         Shared interface components
    theme.py              Shared responsive styling
tests/
scripts/
```

The health route is a liveness signal only. There is no database, external
service integration, health dataset, or readiness aggregation.

## Planned capability boundaries

As requirements and validated data become available, future modules may cover
data engineering, geospatial intelligence, accessibility, health equity,
optimization, simulation, AI-assisted planning, and impact evaluation and
reporting. These are roadmap areas, not implemented services. Add abstractions
when a concrete use case requires them.

## Decision-support safeguards

- Keep source provenance, dates, coverage, and limitations visible for future
  datasets and analytical outputs.
- Separate observed data from synthetic examples.
- Make assumptions and human review explicit for planning recommendations.
- Do not diagnose, recommend treatment, or replace community and clinical
  expertise.
