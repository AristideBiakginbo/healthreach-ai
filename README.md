# HealthReach AI

- Product-facing brand: **HealthReach**
- Tagline: **Bring healthcare closer to everyone.**

HealthReach AI is an international decision-support platform foundation for
healthcare accessibility and resource planning. It is not a diagnosis,
treatment, or clinical decision system, and it is not specific to any country.

## Current status

The application currently provides:

- A public landing page and an empty, responsive planning workspace.
- A FastAPI `GET /api/health` liveness endpoint.
- A separate technical diagnostics page at `/status`.
- A reusable `StudyArea` configuration model with no operational areas or data.

No country or region is currently represented as operational. The study-area
model is a configuration contract, not evidence that any geography or dataset
has been validated. Data ingestion, geographic accessibility analysis,
health-equity measures, optimization, simulation, AI planning, impact
evaluation, authentication, and clinical workflows are **not implemented**.
An offline synthetic pipeline is implemented for testing. It creates clearly
fictional administrative, population, facility, settlement, and road datasets
under a dedicated study-area namespace. The synthetic pipeline does not create
real-world coverage or access estimates.

The `/data` Data Explorer shows the persisted catalog and quality reports for
actual pipeline outputs. It also supports importing local CSV or GeoJSON data.
Imported data remains unvalidated until explicitly checked. Read-only API
endpoints expose `/api/study-areas`, `/api/data/catalog`, `/api/data/status`,
and `/api/data/quality`.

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

## Run locally

```powershell
python -m app.main
```

## Phase 3 accessibility

Run the modeled accessibility pipeline:

```powershell
python scripts/run_accessibility.py `
  --study-area-id morocco-azilal `
  --thresholds 15,30,45,60,90,120
```

The result is written below
`data/processed/morocco-azilal/accessibility-summary.json`.
The `/accessibility` workspace and
`/api/accessibility/summary` endpoint expose the same service results.
These are planning estimates, not claims of real healthcare availability.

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
provenance principles, and [docs/design-system.md](docs/design-system.md) for
the product UI conventions. Development and contribution guidance is in
[CONTRIBUTING.md](CONTRIBUTING.md); security guidance is in
[SECURITY.md](SECURITY.md).
