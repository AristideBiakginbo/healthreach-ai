# Accessibility methodology

## Scope

Phase 3 computes modeled driving accessibility from mapped population cells
to mapped healthcare facilities. `StudyArea` metadata configures the supported
travel mode, thresholds, projected metric CRS, road-speed profile, and
facility categories. Driving is currently the only supported mode; missing or
unsupported travel-mode and CRS settings fail explicitly. The analysis does
not establish actual availability, affordability, service quality, capacity,
or clinical suitability.

## Population demand

WorldPop GeoTIFF population values are read per raster pixel. Nodata and
negative values are excluded. Positive values are retained and tested for
intersection with the study-area boundary. Individual positive values are not
rounded before aggregation. The modeled total must match the raster source
within the documented raster precision tolerance.

## Road graph

The graph remains a directed `networkx.MultiDiGraph`. Existing and parallel
edges are retained. Forward and reverse permitted directions are preserved.
The graph is not converted to undirected for accessibility routing.

Turn restrictions are not resolved as a complete routing engine. A road
category and available `maxspeed` are not evidence of observed speed.

The embedded GraphML CRS is authoritative when present. If it is absent, the
loader accepts a declared CRS only from one validated road catalog record whose
GraphML checksum matches the file being loaded. The study area's projected
analysis CRS is not used as a substitute, and coordinate ranges are never used
to infer a CRS. Loaded coordinates are normalized to WGS84 while preserving
the source CRS and its provenance in graph metadata.

## Travel-time weight

For each edge:

```text
travel_time_s = 3.6 * length_m / speed_kmh
```

Numeric and mph `maxspeed` values are parsed when valid. Missing or invalid
values use the study area's configured road-category speed profile. Unspecified
categories continue to use the identified legacy profile, including its
35 km/h fallback; the persisted configuration identifies this compatibility
behavior. Nodata/NaN values are not interpreted as zero.

## Snapping

Population and facility coordinates are projected using the study area's
configured projected CRS, which must be a valid CRS with metre units. A
SciPy `cKDTree` associates coordinates with road nodes.
The default maximum snapping distance is 5,000 meters for both demand and
facilities. This is a modeling assumption.

## Connector costs

The MVP applies a configurable connector speed of 1.4 m/s. Population and
facility snapping distances contribute connector travel time. This off-network
access cost is explicit and is not inferred from road traffic observations.

## Routing

For a directed graph, the graph is reversed and a virtual source is connected
to eligible facility nodes. Multi-source Dijkstra propagates travel time to
population nodes. Facility and population connector distances are separated
from road-network travel time.

## Coverage

For threshold `T`:

```text
covered population = sum(population for reachable cells with time <= T)
coverage percent = 100 * covered population / total valid population
```

Thresholds come from the selected study area's metadata. Areas without a
configured list use the explicitly identified legacy compatibility defaults
of 15, 30, 45, 60, 90, and 120 minutes. These values are planning assumptions,
not universal clinical standards.

Facility categories come from the selected study area's configured category
list when present. Otherwise, all distinct categories in that area's mapped
facility dataset are available and included by default. A requested or
configured category absent from the dataset is rejected.

That fallback is an application rule, not evidence that every mapped category is
the institutionally preferred service scope. The active Azilal baseline
therefore labels its scope as `clinic`, `doctor`, and `hospital` (56 mapped
facilities), but makes no claim that hospitals must be included or that an
earlier clinic-plus-doctor selection was wrong.

Unreachable and unsnapped population remain in the denominator.

When reachable cells are reported, results include population-weighted mean,
median, 25th, 75th, and 90th percentile travel time. Coverage is also grouped
into 0-15, 15-30, 30-45, 45-60, 60-90, 90-120, and over-120 minute intervals.

## Caching and invalidation

The service uses a bounded in-memory cache for route results. Its key includes
source dataset fingerprints, facility filtering, snapping settings, connector
speed, the study-area identifier, and the resolved configuration
(travel mode, thresholds, CRS, population reference year, road-speed profile,
and facility categories). A configuration or source-data change invalidates the
matching cached analysis.

The original `configuration_fingerprint` is now explicitly labelled **legacy
configuration-fingerprint v1**. It is retained so existing artifacts remain
readable, but it hashes only the resolved study-area configuration. It does not
bind run-specific `facility_types`/effective categories, the selected threshold
subset, connector speed, snapping limits, dataset checksums, algorithm version,
population allocation method, or routing method. Two different selections run
against the same resolved study-area configuration can therefore share a v1
value. It must not be presented as a complete result configuration.

New analyses additionally record a versioned, deterministic **result-affecting
fingerprint v2** (`result_fingerprint`, schema
`study-area-accessibility-fingerprint-v2`). Canonical compact JSON with sorted
keys covers:

- study-area identifier, algorithm version and resolved configuration metadata;
- the effective selected facility categories and selected thresholds;
- maximum population and facility snapping distances and connector speed;
- the source checksum map (and derived dataset fingerprint);
- population reference year, allocation method and denominator definition;
- routing method and road-graph source CRS/provenance.

The payload has no timestamps or random values. New metadata records the schema
version alongside the fingerprint. Freshness assessment recomputes v2 from the
recorded run parameters, the resolved current configuration, and the verified
source checksums; a missing, malformed, conflicting or mismatched v2 record
fails closed. Older artifacts keep their original v1 or v2 compatibility
checks and are reported as legacy, with the run-specific fingerprint explicitly
unavailable. They are never relabelled as v2 and are not backfilled.

## Current persisted Azilal baseline

The following values were independently reconciled from the existing persisted
artifact without running accessibility:

- Analysis ID: `509765be7a5c440a003990f7`
- Created: `2026-12-24T13:55:46.508867+00:00`
- Included scope: `clinic`, `doctor`, `hospital`; 56 mapped facilities
- Threshold: 30 minutes; travel mode: driving; connector speed: 1.4 m/s
- Eligible modeled population: 472,370.22970271856
- Covered modeled population: 141,023.13785383105
- Coverage: 29.85436612772624%
- Population outside the modeled 30-minute accessibility threshold:
  331,347.0918488875 (70.14563387227376%); includes reachable-beyond,
  network-unreachable and unsnapped population
- GeoParquet: 1,460 rows; 1,058 reachable, 384 network-unreachable, 18 unsnapped;
  all rows carry the analysis ID

The summary's 30-minute numerator and percentage reconcile exactly to the cell
GeoParquet. Source checksums and the legacy configuration fingerprint v1 also
agree. The result-affecting fingerprint v2 is **unavailable** for this artifact
because it predates that schema; this is shown explicitly rather than invented.
The older 120-minute 74.496% figure came from a superseded artifact that is no
longer available and is not part of the current baseline.

These values describe modeled geographic accessibility and its assumptions,
not confirmed healthcare deprivation, actual service availability, capacity or
clinical outcomes. See
[`demonstration-methodology-note.md`](./demonstration-methodology-note.md) for
the institutional demonstration note and
[`accessibility-provenance-review.md`](./accessibility-provenance-review.md)
for the full audit.
