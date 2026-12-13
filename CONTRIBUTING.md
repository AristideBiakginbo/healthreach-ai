# Contributing

HealthReach AI is an early-stage, Python-first decision-support project. Keep
changes small, typed, testable, and grounded in clearly identified sources.

## Development setup

Use Python 3.12 and the setup commands in [README.md](README.md). Activate the
project virtual environment before running checks.

## Engineering expectations

- Keep the application a modular monolith; introduce boundaries when a real
  capability needs them, not speculatively.
- Prefer typed, focused functions and existing project conventions.
- Add focused tests for behavior introduced or fixed by a change.
- Run `python -m pip check`, `python -m ruff check .`, `python -m pytest`,
  `python -m mypy app`, and `git diff --check` before opening a pull request.
- Run `python scripts/check_python_ratio.py` to verify the Python source share
  remains at or above 90%.
- Update directly related documentation when behavior or architecture changes.
- Keep secrets, personal health information, and large raw datasets out of Git.
- Clearly label synthetic data and never present illustrative values as
  observed facts.
- Treat product outputs as decision support; do not make diagnosis or
  treatment recommendations.

## Pull requests

Describe the user-facing and technical change, tests run, data provenance
implications, and known limitations. Do not claim validation, impact, or
performance that has not been measured.
