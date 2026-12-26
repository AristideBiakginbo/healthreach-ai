# HealthReach AI

- Product-facing brand: **HealthReach**
- Tagline: **Bring healthcare closer to everyone.**

HealthReach AI is an international decision-support platform foundation for
healthcare accessibility and resource planning. It is not a diagnosis,
treatment, or clinical decision system, and it is not specific to any country.

## Current status

The application currently provides:

- A public landing page and responsive planning workspace with catalog-backed
  study-area context and technical diagnostics.
- A FastAPI `GET /api/health` liveness endpoint.
- A separate technical diagnostics page at `/status`.
- A reusable `StudyArea` configuration model and study-area-isolated dataset
  catalog.
- Modeled accessibility and cell-level access-priority screening for study
  areas with persisted analysis outputs.
- A Phase 5A candidate-generation and sparse directed-routing foundation
  with a standalone Phase 5B.1 maximum-coverage solver.
- Local password authentication with persistent SQLite sessions, Argon2id
  password hashing, CSRF protection, RBAC, and organization-aware study-area
  isolation.

The Azilal pilot has cataloged boundary, population, mapped facility, and road
inputs. Its outputs are modeled planning estimates; they do not prove actual
service availability, capacity, affordability, or clinical suitability. Phase
4 presents the population not demonstrated within a selected modeled threshold.
It is not a weighted health-equity index, clinical risk, or proof of lack of
healthcare access. Administrative comparisons are unavailable when only the
study-area boundary polygon is present.

Phase 5A adds reproducible, hypothetical road-associated candidate sets and
sparse candidate-to-demand routing. Phase 5B.1 adds a deterministic MCLP-style
solver over those persisted artifacts, exposed through the Resource Planning
page and optimization API. Solver execution requires an explicit user action
and compatible persisted inputs. Candidate locations do not have verified
parking, land access, ownership, permissions, safety, or operational feasibility.

An offline synthetic pipeline is implemented for testing. It creates clearly
fictional administrative, population, facility, settlement, and road datasets
under a dedicated study-area namespace. Synthetic outputs remain separate from
real study-area outputs and are not real-world coverage estimates.

The `/data` Data Explorer shows the persisted catalog and quality reports for
actual pipeline outputs. It also supports importing local CSV or GeoJSON data.
Imports are cataloged as downloaded and not assessed; no generic imported-data
validation action is currently available, so ingestion alone never marks them
validated. Read-only API
endpoints expose `/api/study-areas`, `/api/data/catalog`, `/api/data/status`,
`/api/data/quality`, and `/api/equity/status`, `/summary`, `/results`, and
`/sensitivity`.

## Global-first architecture

Study areas are independent configurations identified with ISO 3166 alpha-2
country-code format, administrative context, optional boundary references and
bounds, projected CRS, population reference year, dataset references, travel
mode, accessibility thresholds, timezone, currency, and data-availability
state. The model validates identifier shape and configuration values; a future
source catalog must verify assigned ISO codes and study-area data before a
configuration is marked validated.

Future provider adapters may support internationally available sources such
as WorldPop, OpenStreetMap, geoBoundaries, WHO, World Bank, Humanitarian Data
Exchange, and Copernicus, alongside documented national, regional, and local
datasets. These are candidate sources only; none are connected today, and
coverage and licensing must be checked for each study area.

## Requirements

- Python 3.12
- Git

## Setup

Create and activate a virtual environment, then install the project and its
development tools:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
Copy-Item .env.example .env
```

`.env` is local-only and ignored by Git. Do not put credentials, personal
health information, or other sensitive data in this project.
`PREFERRED_REAL_PILOT_STUDY_AREA_ID` can optionally identify the preferred
default real pilot. It is honored only when the study area is eligible and has
validated real catalog data; otherwise, the application selects a deterministic
eligible fallback. The selected area's real, synthetic, or mixed classification
is shown in the workspace.

## Run locally

```powershell
$env:AUTH_BOOTSTRAP_TOKEN = "<high-entropy bootstrap secret>"
.\.venv\Scripts\python.exe scripts\provision_first_administrator.py
$env:AUTH_BOOTSTRAP_TOKEN = $null
.\.venv\Scripts\python.exe -m app.main
```

Public registration is disabled. The bootstrap token is required only once,
and real credentials must never be committed. The login page is available at
`/login`. Authentication and deployment details are documented in
`docs/authentication.md`.

## Phase 3 accessibility

Run the modeled accessibility pipeline:

```powershell
python scripts/run_accessibility.py `
  --study-area-id morocco-azilal `
  --thresholds 15,30,45,60,90,120
```

The result is written below
`data/processed/morocco-azilal/accessibility-summary.json`.
Cell-level results are stored as GeoParquet in
`data/processed/morocco-azilal/accessibility-cells.parquet`, with checksums and
analysis assumptions in `accessibility-analysis.json`.
The `/accessibility` workspace and
`/api/accessibility/summary` endpoint expose the same service results.
These are planning estimates, not claims of real healthcare availability.
Accessibility and derived priority views display the analysis ID, timestamp,
facility scope, travel mode and threshold, population dataset and denominator,
coverage and the modeled threshold complement together. New runs record a
versioned result-affecting fingerprint; legacy artifacts remain readable but
show their run-specific fingerprint as unavailable rather than reinterpreting
the old configuration fingerprint. See
[`docs/demonstration-methodology-note.md`](docs/demonstration-methodology-note.md)
and [`docs/accessibility-provenance-review.md`](docs/accessibility-provenance-review.md).

## Phase 4 priority screening

Run the accessibility command above to create the reusable cell-level
GeoParquet and analysis metadata. Open `/priority` for the six-threshold
population-raster-cell screen. The score is `100 - modeled coverage percent`;
its label is “Population not demonstrated within modeled threshold.” The
Azilal boundary contains one administrative polygon, so the page does not
present administrative-area rankings or ranking robustness statistics.
Population nodata, observed zero, invalid inputs, and unavailable results are
reported distinctly; nodata is not interpreted as zero population.
Raster coordinates use the source CRS and persisted footprints are WGS84.
Intersecting raster cells retain their source population values without
fractional area weighting; validate that boundary-cell allocation assumption
for each raster. GeoJSON demand features outside the study boundary are
excluded and reported in data-quality metadata.

## Phase 5A candidate and Phase 5B.1 solver foundation

The `app/optimization/` package captures an explicitly selected persisted
accessibility analysis, creates deterministic population-weighted medoid
candidates, and stores sparse candidate-to-demand travel-time relations below
`data/processed/<study-area-id>/optimization/`. These artifacts are separate
from Phase 3 accessibility and Phase 4 screening outputs. Graph coordinates
are normalized to WGS84 only from an explicit CRS; metric snapping and
clustering use the configured study-area projected CRS.

No candidate-pool size or spacing default is asserted without benchmarking.
The standalone solver maximizes newly covered modeled population subject to
an at-most-`p` site limit and a travel-time threshold. It rejects incomplete
routing for any eligible candidate and thresholds below the candidate set's
generation threshold, where the sparse demand universe would be incomplete.
Results are checksummed, immutable artifacts under
`data/processed/<study-area-id>/optimization/solutions/`. The Resource Planning
page exposes input discovery, scenario validation, explicit solver execution,
and persisted-solution retrieval. See
[docs/optimization-methodology.md](docs/optimization-methodology.md) for the
mathematical formulation, provenance, and limitations.

Open <http://127.0.0.1:8080>. The API liveness response is available at
<http://127.0.0.1:8080/api/health>; the planning workspace is at
<http://127.0.0.1:8080/workspace>; diagnostics are at
<http://127.0.0.1:8080/status>.

The health endpoint indicates only that the application process can respond.
It does not check the readiness of external services or data sources.

## Quality checks

Run these commands from the repository root:

```powershell
python -m pip check
python -m ruff check .
python -m pytest
python -m mypy app
python scripts/check_python_ratio.py
git diff --check
```

## Synthetic Phase 2 pipeline

Run the deterministic offline pipeline:

```powershell
python scripts/run_synthetic_pipeline.py
```

It writes separate synthetic outputs below `data/processed/<study-area-id>/`
and persistent metadata below `data/metadata/`. Both locations are ignored by
Git. Outputs are classified as synthetic and must not be used for real
planning.

## Real-data acquisition

The reproducible real-study-area command is:

```powershell
python scripts/acquire_real_study_area.py `
  --study-area-id morocco-azilal `
  --country-code MA `
  --iso3 MAR `
  --country-name Morocco `
  --administrative-area Azilal `
  --administrative-level 2 `
  --population-year 2025 `
  --population-resolution 1km `
  --travel-mode driving `
  --boundary-buffer-meters 2000 `
  --timezone Africa/Casablanca `
  --currency MAD
```

The command acquires a boundary, population raster, healthcare facilities,
and a bounded driving network. It registers the study area only after the
operation reaches the full pipeline; provider failures remain explicit and do
not fall back to synthetic datasets.

For offline OSM recovery, download or cache the configurable PBF at
`data/raw/osm/morocco-latest.osm.pbf`, then run:

```powershell
python scripts/acquire_real_study_area_offline.py
```

The offline pipeline uses a 10 km OSM buffer for Azilal and registers
`morocco-azilal` only after boundary, population, facility, and road validation
passes. The PBF source is
<https://download.geofabrik.de/africa/morocco-latest.osm.pbf>, licensed under
OpenStreetMap terms and excluded from Git.

The ratio script measures non-blank source lines in Python against source lines
in the project, excluding virtual environments, generated/build output,
vendored code, and raw or external data directories. Its 90% threshold is a
project-source check, not a measure of repository file count.

## Architecture, data, and design

See [docs/architecture.md](docs/architecture.md) for the modular-monolith and
global-first boundaries, [docs/data-sources.md](docs/data-sources.md) for data
provenance principles, [docs/optimization-methodology.md](docs/optimization-methodology.md)
for Phase 5A contracts, and [docs/design-system.md](docs/design-system.md) for
the product UI conventions. Development and contribution guidance is in
[CONTRIBUTING.md](CONTRIBUTING.md); security guidance is in
[SECURITY.md](SECURITY.md).
