# HealthReach AI

**Bring healthcare closer to everyone.**

HealthReach AI is a decision-support platform in development for understanding
healthcare accessibility and planning mobile services. It is not a diagnosis,
treatment, or clinical decision system.

## Phase 1 status

This repository contains the application foundation only:

- A responsive NiceGUI landing page and truthful technical status page.
- A FastAPI `GET /api/health` liveness endpoint.
- Environment-based configuration with `pydantic-settings`.
- Initial tests, lint/type-check configuration, and a GitHub Actions workflow.

Geospatial analysis, data ingestion, health-equity measures, accessibility
analysis, optimization, simulation, AI planning, impact evaluation,
authentication, and clinical workflows are **not implemented**. No real or
synthetic health or geographic datasets are included or connected. The
application currently makes no population, access, or impact estimates.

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

Open <http://127.0.0.1:8080>. The API liveness response is available at
<http://127.0.0.1:8080/api/health>; the technical status page is at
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

The ratio script measures non-blank source lines in Python against source lines
in the project, excluding virtual environments, generated/build output,
vendored code, and raw or external data directories. Its 90% threshold is a
project-source check, not a measure of repository file count.

## Architecture and data

See [docs/architecture.md](docs/architecture.md) for the modular-monolith
boundaries and [docs/data-sources.md](docs/data-sources.md) for data
provenance principles. Development and contribution guidance is in
[CONTRIBUTING.md](CONTRIBUTING.md); security guidance is in [SECURITY.md](SECURITY.md).
