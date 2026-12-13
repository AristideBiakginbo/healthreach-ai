# Data sources and provenance

## Current state

No real or synthetic health, population, facility, travel, or geographic
datasets are bundled, ingested, or queried by this Phase 1 foundation. The
application currently presents no geographic accessibility analysis,
community estimates, or measured impact.

## Future data intake

Before adding a source, document:

- Publisher, source URL, collection date, update cadence, geographic coverage,
  and license or terms of use.
- Whether data is observed, modeled, synthetic, or otherwise transformed.
- The unit of observation, relevant definitions, missingness, and known
  limitations.
- Privacy, sensitivity, and aggregation considerations; do not add patient
  records or protected health information.
- Validation and reproducibility steps, including any transformations.

Store large raw and externally obtained files outside version control under
ignored `data/raw/` or `data/external/` directories. Do not describe a source
as connected until the application actually ingests and uses it.

## Reporting

Future reports should distinguish measured observations from modeled
scenarios, disclose assumptions and uncertainty, and avoid causal or impact
claims unless supported by an appropriate evaluation design.
