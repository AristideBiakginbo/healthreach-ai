# Data sources and provenance

## Current state

No real or synthetic population, health-facility, travel, or geographic
datasets are bundled, imported, or queried. There are no validated study
areas, accessibility analyses, community estimates, or measured impacts.

## Candidate international providers

These are candidates for future, study-area-specific adapters, not sources
connected to this application:

| Provider | Potential data role |
| --- | --- |
| WorldPop | Population distribution products |
| OpenStreetMap | Community-contributed roads, places, and facilities |
| geoBoundaries | Administrative boundary datasets |
| WHO | Public health data and indicators |
| World Bank | International development and country indicators |
| Humanitarian Data Exchange | Humanitarian and country-level datasets |
| Copernicus | Earth observation and environmental products |

Availability, definitions, licensing, resolution, currency, and geographic
coverage vary by product and country. Do not infer that a provider covers a
study area or that its data is suitable for a particular analysis. Check the
specific product and terms before use. National, regional, and documented
local imports should be supported through separate adapters when appropriate.

## Study-area data requirements

Before representing a study area as validated, document:

- Country and administrative identifiers, boundary source and version, CRS,
  and geographic coverage.
- Dataset publisher, product, source URL, license, reference year, collection
  date, update cadence, and transformations.
- Whether values are observed, modeled, synthetic, or derived; include units,
  definitions, missingness, and limitations.
- Data availability by geography and variable; do not assume globally
  consistent completeness.
- Privacy, sensitivity, aggregation, validation, and reproducibility controls.

`StudyArea.data_availability` defaults to `not_assessed`. A configuration
record or provider name alone is not evidence that data was downloaded,
validated, or made operational. Store large raw and externally sourced files
outside version control under ignored `data/raw/` or `data/external/`
directories. Do not add patient records or protected health information.

## Reporting

Separate measured observations from modeled scenarios, disclose assumptions
and uncertainty, and avoid causal or impact claims unless supported by an
appropriate evaluation design. Configurable travel thresholds, speeds,
facility categories, and costs are planning assumptions, not universal
clinical or regulatory standards.
