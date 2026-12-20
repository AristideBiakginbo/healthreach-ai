# Architecture

## Application foundation

HealthReach AI is a Python 3.12 modular monolith. One FastAPI application
serves its API and NiceGUI public pages, workspace, and diagnostics in the
same process. This keeps the foundation simple while allowing capabilities
to gain explicit boundaries when implemented.

```text
app/
  main.py                 FastAPI application and NiceGUI registration
  config.py               Environment-based runtime settings
  api/
    health.py             Liveness route
    schemas.py            Typed API response
  domain/
    study_area.py         Country-independent study area configuration
  equity/
    schemas.py            Status and population-component contracts
    indicators.py         Access-priority and sensitivity calculations
    service.py            Study-area-scoped persisted-result access
  api/
    equity.py             Equity screening endpoints
  ui/
    copy.py               Shared product identity and navigation copy
    pages.py              Landing, empty workspace, and diagnostics
    components.py         Shared navigation, page, and empty-state components
    theme.py              Design tokens and responsive styling
tests/
scripts/
```

## Phase 2 data engineering boundary

The `app/data_engineering/` package implements local, study-area-scoped
metadata, schemas, validation, catalog persistence, provider adapters, and an
offline synthetic pipeline. It does not implement accessibility scoring,
optimization, or AI planning.

Data is isolated by a validated study-area namespace. Persistent JSON metadata
is stored below `data/metadata/`; processed outputs below
`data/processed/<study-area-id>/`; raw downloads below ignored `data/raw/`.
No absolute user-controlled path is exposed by the API or UI.

The synthetic pipeline is deterministic and does not replace real provider
results. Provider adapters are candidates and external downloads remain
unvalidated until catalog and quality checks are complete.

`GET /api/health` is a liveness signal only. There is no database, external
service integration, health dataset, or readiness aggregation.

## Phase 3 geospatial boundary

`app/geospatial/` contains population raster conversion, projected snapping,
road travel-time weights, reversed-graph Dijkstra, coverage metrics, caching,
and a reusable accessibility service. It consumes validated study-area datasets
and does not hardcode a country or territory.

The accessibility service caches threshold-independent routing results and
invalidates them with source dataset fingerprints. Analytic results remain
separate from UI rendering and are reusable by the API.

Accessibility runs persist cell geometries and modeled results in a
study-area-scoped GeoParquet file. A compact analysis metadata JSON records
checksums, parameters, timestamps, data classification, and quality counts;
the established summary JSON response remains available.

## Phase 4 equity and priority screening

`app/equity/` derives a transparent access-priority screening measure from
persisted population-raster-cell results. It does not create a weighted
multi-indicator equity index. The selected threshold coverage and its
complement are calculated from eligible modeled population, with four
mutually-exclusive components retained in count and percent form.

The current Azilal administrative boundary contains one polygon. The initial
screen therefore presents raster-cell results and explicitly reports
administrative comparisons as unavailable. Future aggregation may consume
comparable administrative or custom polygons, but must validate their
provenance, spatial coverage, and population completeness before reporting
between-area rankings.

## Global-first study areas

`app/domain/study_area.py` defines a reusable `StudyArea` configuration with:

- Stable identifier, country name, ISO 3166 alpha-2 code format, and optional
  administrative region and level.
- Optional boundary reference, WGS84 bounds, and projected CRS.
- Optional population reference year and dataset references.
- Configurable travel mode and accessibility thresholds.
- Optional IANA timezone and ISO 4217 currency code.
- Explicit data availability, defaulting to `not_assessed`.

The model validates code format, coordinate ranges, timezone names, and
positive accessibility thresholds. It does not confirm that a country code is
assigned, that a boundary or CRS is appropriate, or that a dataset is present
or valid. Those checks belong to future source-catalog and study-area
validation workflows. No study area is configured or operational now.

Country-specific boundaries and source metadata belong in separate study-area
configuration, not in reusable analytical algorithms. Future analysis should
receive explicit assumptions and data references and must not treat travel
thresholds, speeds, facility categories, costs, or constraints as universal
clinical or regulatory standards.

## Future capability boundaries

Future work may add provider adapters, data engineering, geospatial
intelligence, accessibility, health equity, optimization, simulation,
AI-assisted planning, and impact evaluation and reporting. These are not
implemented services. Do not build a global-scale ingestion pipeline or
worldwide dataset for the hackathon; validate a bounded study area first.

## Decision-support safeguards

- Preserve source, license, reference date, geographic coverage, and
  limitations for every future dataset.
- Distinguish observed, modeled, synthetic, and transformed data.
- Do not mark an area operational until its required datasets are validated.
- Make planning assumptions and human review explicit.
- Do not diagnose, recommend treatment, or replace community and clinical
  expertise.
