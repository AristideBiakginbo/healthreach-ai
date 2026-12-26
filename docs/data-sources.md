# Data sources and provenance

## Current state

The bounded Azilal pilot has cataloged boundary, WorldPop population, OSM
facility, and OSM road-network inputs. The synthetic pipeline is also available
for tests in a separate study-area namespace. Provider availability and
validation apply only to the specific recorded product and study area; they do
not imply comprehensive or equivalent coverage elsewhere.

The modeled accessibility and cell-level priority outputs are transformations
of these sources, not additional observations. They do not establish that a
mapped facility is operational, has capacity, or is clinically appropriate.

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

The accessibility summary is persisted as JSON. Cell-level geometry and route
results are persisted as GeoParquet below the study-area processed directory.
The associated analysis metadata records source checksums, analysis
parameters, creation time, data classification, population raster quality
counts, and the selected mapped facility count. Generated outputs are local
processed artifacts and are not committed as large raw data.

## Phase 4 priority screening provenance

Priority screening reads the persisted cell-level accessibility outputs and
the analysis metadata. It does not add demographic vulnerability indicators,
facility capacity, or a weighted composite index. The access-priority score is
the complement of modeled population coverage at the selected threshold.
Reachable-beyond-threshold, network-unreachable, and unsnapped population
remain separate from the within-threshold component.

The Azilal administrative GeoJSON contains one polygon. It is suitable as the
study-area outline, not for administrative subarea comparisons. Current
priority visualization is explicitly raster-cell screening. Administrative
ranking statistics remain unavailable until comparable subarea boundary data
and complete, validated population aggregation are supplied.

For the current population raster, nodata pixels are reported separately from
valid zero-population pixels. Nodata is never interpreted as an observed zero.
Raster nodata counts describe the source raster extent and are not by
themselves a measure of missing population inside the study-area boundary.
Raster cell coordinates are read using the declared raster CRS, and cell
footprints are transformed to WGS84 for persisted screening. Intersecting
source cells retain their full population value; the displayed clipped
footprint is not used to fractionally reallocate population. Confirm that
allocation is appropriate for each source raster, especially when it is not
already masked to the study boundary. Population GeoJSON features outside the
study boundary are excluded and their population is recorded in quality
metadata rather than added to eligible demand.

Availability, definitions, licensing, resolution, currency, and geographic
coverage vary by product and country. Do not infer that a provider covers a
study area or that its data is suitable for a particular analysis. Check the
specific product and terms before use. National, regional, and documented
local imports should be supported through separate adapters when appropriate.

## M2 health-burden source status

`data/metadata/health_burden_catalog.json` defines WHO GHO indicator
`MDG_0000000020`, TB incidence per 100 000 population per year. The adapter
preserves WHO's annual country geography, source update timestamp, display
value, numeric value, and low/high uncertainty bounds. This is a modeled WHO
estimate, not a notification count or observed local rate.

At source verification on 23 December 2026, the WHO API returned Morocco
country-year records for 2000–2025. Actual rows and availability can change;
the importer only persists records returned by a specific explicit request.
The repository does not bundle an imported WHO snapshot. Use
`python -m scripts.ingest_who_gho_tb_incidence` only after confirming the
specific data reuse terms. WHO's general copyright guidance includes
non-commercial publication licensing and requires permission for commercial
use; the current catalog correctly records the source's license state as
`review_required`.

The WHO country code `MAR` is a national geography, not the Azilal province.
The M2 service reports the indicator unavailable for the current Azilal
boundary and does not allocate national estimates to that area. No local
observation is not zero burden. Source vintage differences must be reviewed:
WHO warns that TB burden estimates can change between report editions. See
[`health-burden-methodology.md`](./health-burden-methodology.md) for the
indicator definition, API and estimation-method links, exact geography rules,
status semantics, and future deterministic agent-tool boundary. The 2026
report's new state-space method was specifically applied to Mongolia and
Thailand; it is not assumed to describe WHO's Morocco estimate.

## Phase 5A candidate and routing provenance

Phase 5A reuses a specifically identified persisted Phase 3 analysis; it does
not rerun accessibility or replace its summary or cell outputs. The initial
Azilal baseline is analysis
`903d2fe3b226391c4d92effa`, selecting 10 mapped hospitals from 56 mapped OSM
healthcare features. These mapped features have no verified capacity or
operational status and are not automatically treated as candidate sites.
Baseline snapshots preserve the analysis ID, selected facility types,
parameters, source checksums, cell-output checksum, analysis timestamp, road
source CRS, and metric CRS.

Optimization artifacts are stored separately under
`data/processed/<study-area-id>/optimization/`. Candidate GeoParquet contains
the snapped road-node point when eligible and anchor-cell coordinates;
support and demand tables use stable cell IDs without duplicating cell
geometries. Sparse routing Parquet contains only reachable pairs. The
candidate status table and relation manifest distinguish completed routing
from uncomputed pairs; no absent sparse row is treated as a zero-time route.
Every artifact records the baseline identity, source checksums, CRS contract,
parameters, algorithm version, and creation time.

Graph node coordinates are normalized to EPSG:4326 from a recognized
GraphML CRS or the declared road dataset CRS. Unknown or conflicting CRS is
rejected. The configured study-area projected CRS must use metres for
snapping and clustering. Projected source graph coordinates are transformed
for node location only; directed edges, lengths, and travel-time weights keep
their established Phase 3 meaning.

Candidates are hypothetical road-associated medoid points selected from
positive-population demand cells not demonstrated within the chosen baseline
threshold. Unsnapped cells remain in exclusion counts and are not routable.
Candidate-to-demand routing uses reversed directed edges to represent travel
from demand toward the proposed site, with candidate and demand connector
times recorded separately. It does not verify parking, access rights,
ownership, permission, safety, or mobile-clinic operating conditions.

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

## M2.4 verified health-burden sources

- **WHO GHO OData API (`who-gho-tb-incidence-rate`):** Country-level (`MAR`)
  annual TB incidence rate (`MDG_0000000020`, `modeled`, 2000–2025, 95% UI
  bounds). `license_status = review_required` (CC BY 4.0 / CC BY-NC-SA 3.0 IGO
  product review).
- **Morocco Ministry of Health *Santé en Chiffres 2024 VF*
  (`morocco-msps-sante-en-chiffres-2024`):** Observed DELM mandatory
  notifications from `Tableau 80` (p. 106) and `Tableau 81` (p. 107) for
  Azilal (`PROVINCE`), Béni Mellal-Khénifra (`REGION`), and Morocco
  (`COUNTRY`). `license_status = review_required` (PDF has no explicit open
  license tag).
- **Morocco Ministry of Health / HCP *ENPSF 2018 Principaux Indicateurs
  Régionaux* (`morocco-enpsf-2018-regional`):** Survey-derived (`estimated`)
  chronic-disease, diabetes, and hypertension proportions from `Figures 3.1,
  3.3, 3.4` (pp. 16–17) at `REGION` (Béni Mellal-Khénifra, 1,080 households)
  and `COUNTRY` (`MAR`) levels only. `license_status = review_required`.

## Reporting

Separate measured observations from modeled scenarios, disclose assumptions
and uncertainty, and avoid causal or impact claims unless supported by an
appropriate evaluation design. Configurable travel thresholds, speeds,
facility categories, and costs are planning assumptions, not universal
clinical or regulatory standards.
