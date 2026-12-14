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

## Implemented Phase 2 code status

The following provider/import capabilities exist as bounded adapters or local
imports, but have not been marked as operational for any real study area:

- geoBoundaries boundary metadata and GeoJSON download adapter.
- Local WorldPop GeoTIFF import with CRS and nodata inspection.
- OpenStreetMap healthcare facility and road-network adapters using OSMnx.
- Local CSV and GeoJSON imports.

## Phase 2.1 acquisition results

The previous geoBoundaries 404 was caused by an incorrect adapter URL:
the implementation omitted the required `gbOpen` release segment. The corrected
endpoint is `https://www.geoboundaries.org/api/current/gbOpen/{ISO3}/ADM{n}/`.

The Morocco ADM2 endpoint
`https://www.geoboundaries.org/api/current/gbOpen/MAR/ADM2/` returned HTTP 200.
It identifies the `Province d'Azilal` boundary and reports license
`Open Data Commons Open Database License 1.0`.

Downloaded and structurally validated:

- Morocco ADM2 GeoJSON: 3,201,843 bytes.
- Azilal polygon: 9,978 bytes.
- WorldPop 2025 1 km population GeoTIFF: 16,553 bytes.

The WorldPop raster is EPSG:4326, uses 0.00833333 degree pixels, has nodata
value `-99999`, contains no negative values, and reports a population total of
472,370.19 people from the raster (472,370.23 in the API response header).
This is a modeled population estimate, not an exact census.

Live OpenStreetMap healthcare-facility and road-network requests were
attempted but exceeded the bounded wait timeout and produced no usable OSM
dataset files. These datasets remain unavailable and unvalidated. No real
study area is marked validated or operational until boundary, population,
facilities, and roads are all acquired and checked.

## Phase 2.2 offline OSM recovery

The offline provider uses Pyrosm and a local Geofabrik Morocco PBF extract.
The PBF source is
`https://download.geofabrik.de/africa/morocco-latest.osm.pbf`; the provider
streams it to `data/raw/osm/morocco-latest.osm.pbf`, which is ignored by Git.

Azilal uses a configurable 10 km modeling buffer for OSM extraction. The core
population raster remains restricted to the selected administrative boundary.
Healthcare facilities are deduplicated conservatively within 25 meters and only
by source identifier or that conservative proximity rule.

The actual PBF snapshot was 245,211,917 bytes with SHA256
`9a8a443f71167e923f355cb7c8f62430ec1426c5e68d93806e2b4187ea8a0036`.

The extracted results contain 56 facilities: 33 doctors, 13 clinics, and
10 hospitals. The driving graph contains 441,160 nodes and 525,488 edges,
85 weak components, 215,337 strong components, and a largest weak component
of 431,878 nodes. GraphML reload and a shortest-path smoke test passed.

## Phase 3 accessibility provenance

The accessibility run consumes the validated Azilal boundary, WorldPop 2025
1 km raster, OSM facilities, and the corrected OSM road GraphML. It does not
create or infer new healthcare records. Population values remain modeled,
facility records remain community-mapped observations, and road speeds are
either parsed from `maxspeed` or estimated from a documented road profile.

The geoBoundaries ADM1 attempt for Morocco was not successful in the current
environment: the endpoint returned HTTP 404 for the bounded request. No
Morocco or Azilal dataset was downloaded or validated. No WorldPop or OSM
country dataset was downloaded. The synthetic pipeline is the only executed
dataset workflow.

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
