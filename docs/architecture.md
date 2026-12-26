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
  data.py               Data catalog endpoints
  equity.py             Equity screening endpoints
  optimization.py       Optimization input, validation, execution, and retrieval
  schemas.py            Typed API request and response contracts
  domain/
    study_area.py         Country-independent study area configuration
  equity/
    schemas.py            Status and population-component contracts
    indicators.py         Access-priority and sensitivity calculations
    service.py            Study-area-scoped persisted-result access
  health_burden/
    schemas.py            Geographic, condition, indicator, observation, and source contracts
    catalog.py            Health indicator and source catalog
    ingestion.py          Explicit immutable snapshot ingestion
    validation.py         Semantic source and observation checks
    aggregation.py        Exact-geography compatibility checks
    service.py            Deterministic persisted-data queries
    providers/who_gho.py  WHO GHO TB incidence-rate adapter
  optimization/
    baseline.py           Explicit persisted-analysis selection and snapshot
    candidates.py         Deterministic weighted-medoid candidate generation
    routing.py            Sparse directed candidate-to-demand routing
    schemas.py            Typed baseline, candidate, and sparse-route contracts
    service.py            Baseline-aware cached graph orchestration
    storage.py            Checksummed optimization artifact persistence
    solver.py              Deterministic MCLP solver
    solution_storage.py    Immutable checksummed solution persistence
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
offline synthetic pipeline.

Data is isolated by a validated study-area namespace. Persistent JSON metadata
is stored below `data/metadata/`; processed outputs below
`data/processed/<study-area-id>/`; raw downloads below ignored `data/raw/`.
No absolute user-controlled path is exposed by the API or UI.

The synthetic pipeline is deterministic and does not replace real provider
results. Provider adapters are candidates and external downloads remain
unvalidated until catalog and quality checks are complete.

`GET /api/health` is a liveness signal only. The UI's data-readiness status is
derived separately from local study-area metadata and the dataset catalog.
M2 adds a typed health-burden catalog and an explicit WHO GHO adapter, but no
WHO observation snapshot is bundled by default. Health API reads and startup
do not make external requests. See
`docs/health-burden-methodology.md` for indicator semantics, licensing,
geographic safeguards, and ingestion instructions.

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

## Phase 5A candidate and routing foundation

`app/optimization/` is separate from accessibility and equity calculations.
It requires an explicit baseline analysis ID, validates source checksums, and
snapshots cell-level GeoParquet output under the optimization artifact
namespace. A later Phase 3 run cannot silently substitute a different facility
selection for an already captured baseline.

Road graph coordinates are normalized to WGS84 from the GraphML CRS or an
explicit road-catalog CRS. Unknown or conflicting CRS values are rejected.
Distances, medoid clustering, and candidate snapping use the study area's
configured projected metric CRS. Existing edge lengths and directionality are
preserved while supported OSMnx edge fields are mapped onto the Phase 3
travel-time contract.

Candidate generation considers positive-population cells not demonstrated
within the selected baseline threshold. Unsnapped cells are excluded from
routable candidates but reported with their population. Population-weighted
k-medoids select existing demand cells; their locations are snapped to road
nodes, duplicate nodes are marked ineligible, and optional minimum spacing is
an explicit recorded parameter. There is no default candidate-pool size or
spacing rule.

Candidate-to-demand routing preserves Phase 3 demand-to-facility semantics by
starting Dijkstra at each candidate on the reversed directed graph. Candidate
and demand connector times are added to network travel time. Only reachable
pairs are stored; each candidate also receives a complete, uncomputed, or
ineligible status so an absent sparse row is never interpreted as zero or
assumed unreachable without completed routing.

Candidate geometry, support-cell relations, and sparse route relations use
GeoParquet/Parquet artifacts below
`data/processed/<study-area-id>/optimization/`. Manifests record baseline and
source identity, checksums, CRS, parameters, algorithm versions, and
timestamps. Phase 5B.1 adds a standalone MCLP solver over validated baseline,
candidate, and sparse-routing artifacts. It persists immutable checksummed
solutions below the study-area optimization namespace. Phase 5B.2 exposes
`GET /api/optimization/inputs`, `POST /api/optimization/validate`,
`POST /api/optimization/solve`, and
`GET /api/optimization/solutions/{solution_id}`. Solving runs only on an
explicit request; startup and page loading do not trigger optimization.
Responses omit filesystem paths, and persisted solutions are checked against
their stored checksums and current source provenance on retrieval. The API adds
no authentication or authorization; deployments exposed beyond a trusted
environment should apply appropriate access controls and resource limits.
Phase 5B.3 adds the `/resource-planning` workspace, which uses these endpoints
for compatible input discovery, validation, explicit execution, and persisted
solution retrieval. A solution ID in the page URL allows a saved result to be
reopened; no solution-history listing is implied. Candidate points do not
establish land access, safety, permission, parking, ownership, or operational
feasibility.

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
validation workflows. Configured study areas may have different availability
states; validation does not establish operational facilities or service
readiness.

Country-specific boundaries and source metadata belong in separate study-area
configuration, not in reusable analytical algorithms. Future analysis should
receive explicit assumptions and data references and must not treat travel
thresholds, speeds, facility categories, costs, or constraints as universal
clinical or regulatory standards.

## Future capability boundaries

Future work may add scenario comparisons, simulation, AI-assisted planning,
and impact evaluation and reporting. These are not implemented services. Do
not build a global-scale ingestion pipeline or worldwide dataset for the
hackathon; validate a bounded study area first.

M2 health-burden services return typed, provenance-bearing observations and
explicit availability/gap states. A study-area storage namespace is not the
observation's geographic scope. Snapshot persistence supports any catalogued
`source_dataset_id` with SHA-256 checksum verification (`ingestion.py`),
curated CSV/JSON ingestion (`providers/curated_table.py`), context-separated
queries (`get_health_burden_context` / `GET /api/health-burden/context`), and
comparability-gated temporal trends (`analyze_health_burden_trend` / `GET
/api/health-burden/trends`).

M3 adds the explainable Health Priority Engine (`app/priority/`,
`GET/POST /api/priority/assess`, `GET /api/priority/sensitivity`, `/health-priority`),
the deterministic-first AI
Agent Orchestration Engine (`app/agent/`, `GET /api/agent/status`,
`GET /api/agent/tools`, `POST /api/agent/chat`, `POST /api/agent/reset`,
`/assistant`), and non-downscaled burden/priority summary cards on `/map`.
Optional LLM synthesis is server-side only and falls back safely to
deterministic mode when unconfigured or unavailable.

## Decision-support safeguards

- Preserve source, license, reference date, geographic coverage, and
  limitations for every future dataset.
- Distinguish observed, modeled, synthetic, and transformed data.
- Do not mark an area operational until its required datasets are validated.
- Make planning assumptions and human review explicit.
- Do not diagnose, recommend treatment, or replace community and clinical
  expertise.
