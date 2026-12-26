# Equity and priority screening methodology

## Purpose and interpretation

This module provides a transparent **modeled access-priority screen**. It is
not a weighted health-equity index, healthcare deprivation measure, clinical
risk score, or proof that people lack healthcare access. Results identify
population that is not demonstrated within a selected modeled travel-time
threshold so planners can investigate the evidence and assumptions.

The current Azilal administrative boundary contains one polygon. The pilot
therefore supports population-raster-cell screening only. Cell-level results
must not be described as administrative-area equity rankings.

## Formula

For spatial unit `j` and threshold `T` minutes:

```text
C_j(T) = 100 * population modeled reachable within T / eligible modeled population
D_j(T) = 100 - C_j(T)
```

`D_j(T)` is displayed as **Population not demonstrated within modeled
threshold**. The eligible denominator is the sum of valid, positive modeled
population represented by persisted demand cells. No min-max normalization,
weights, or cross-area relative scoring is applied.

For an individual raster cell, the population-weighted score is necessarily
binary at a fixed threshold: its population is either modeled within the
threshold or not demonstrated within it. The map communicates that status
alongside the route and snapping details. Area-level percentages become
meaningful only when cells are aggregated into supported spatial units.

## Mutually exclusive population components

Each eligible positive-population cell is assigned once per threshold:

1. `reachable_within_threshold`: Phase 3 reachability is `reachable` and
   modeled total travel time is less than or equal to `T * 60` seconds.
2. `reachable_beyond_threshold`: reachability is `reachable` and modeled
   total travel time is greater than `T * 60` seconds.
3. `network_unreachable`: Phase 3 reachability is `unreachable`.
4. `unsnapped_or_unconnected`: Phase 3 reachability is `unsnapped`.

Each component reports modeled population and percentage of eligible modeled
population. The four counts reconcile to the denominator within an absolute
tolerance of `1e-6` people. Coverage is the first component divided by the
denominator; the priority score is the remaining three components' share.
Unreachable and unsnapped remain separate and do not prove real-world lack of
access.

Invalid population records, missing source data, and observed zeros are not
silently moved into any positive-demand component. A zero denominator results
in `insufficient_data`, not a zero priority score.

## Missingness and data quality

The data contract distinguishes:

- **Observed zero:** a valid source value of zero. It is not a positive demand
  cell and does not increase the eligible population denominator.
- **Nodata/missing:** source raster cells marked nodata. They are counted and
  reported separately; they are never converted to zero population.
- **Invalid:** negative or non-finite population values, invalid geometries,
  or malformed persisted results. Such data is excluded only with an explicit
  quality count and can make analysis insufficient.
- **Unavailable:** required source or persisted analysis artifacts do not
  exist.
- **Insufficient data:** inputs exist, but there is no positive eligible
  population, no selected mapped facility, incomplete cell output, or no
  analysis to use.
- **Ready:** the cell results, source checksums, and required fields are
  available and pass the current structural checks.

For the current Azilal population raster, the source extent contains 23,736
pixels: 1,460 valid positive pixels, zero observed-zero pixels, and 22,276
nodata pixels. The nodata total describes the raster extent; it is not itself
an estimate of missing population inside the study-area boundary.

Raster coordinates are interpreted in the raster's declared CRS. The study
boundary is transformed into that CRS for cell intersection, and persisted
cell footprints and representative locations are transformed to WGS84. A
source pixel that intersects the boundary contributes its full source value;
the clipped footprint is for spatial display, not a population-area fraction.
This avoids re-weighting values already masked by a source product, but
boundary-cell allocation remains a source assumption that must be checked for
each dataset. The method does not infer a sub-cell population distribution.
GeoJSON demand features are included only when their representative point is
within the configured study boundary; excluded population is reported in
quality metadata.

## Spatial units and future aggregation

Cell IDs, population values, result geometry, and route status are persisted
per study area. The GeoParquet output uses one geometry column and stores the
analysis ID on each row; checksums, assumptions, and source quality counts are
kept in a compact companion JSON metadata file.

Future administrative or custom-unit aggregation must validate boundary
provenance, CRS, overlap, coverage, population completeness, and one-to-one
assignment before comparing units. Cell scores must not be presented as
administrative rankings. The current one-polygon Azilal boundary cannot
produce between-administrative-unit rank correlation, top-priority overlap,
or population-exposure rank comparisons.

## Sensitivity

The same persisted routes are evaluated at 15, 30, 45, 60, 90, and 120
minutes. For each threshold the API reports coverage, priority score, and the
four counts and percentages. Thresholds are scenario assumptions, not
universal clinical or policy standards.

Administrative ranking sensitivity is explicitly unavailable for a single
polygon. A reusable comparison helper supports future complete sets of
comparable unit scores and populations; it reports rank correlation, top-`k`
overlap, rank changes, and population exposure change only when the required
units are present. No statistical robustness claim is made for cell-level
threshold maps.

## Provenance and reproducibility

Accessibility cell outputs are stored below
`data/processed/<study-area-id>/accessibility-cells.parquet`. The adjacent
`accessibility-analysis.json` records:

- deterministic analysis identifier and creation timestamp;
- algorithm version and thresholds;
- facility filter, driving mode, snapping limits, and connector speed;
- checksums for boundary, population, facilities, and road source files;
- real/synthetic classification and population quality counts.

The source checksums and accessibility provenance are checked before serving
persisted equity outputs. If a source or the resolved analytical configuration
changes, the equity endpoints report insufficient data until the accessibility
analysis is rerun. A legacy configuration-fingerprint v1 verification does not
establish the run-specific facility/threshold fingerprint; new analyses record
the versioned result-affecting fingerprint v2 described in
[`accessibility-methodology.md`](./accessibility-methodology.md). Raw sources
and generated local outputs are not copied into version control.

## Phase 3 model assumptions and limitations

The analysis inherits Phase 3 limitations: WorldPop population is modeled;
OSM mapped facilities may be incomplete and have no verified capacity or
operating status; road speeds are recorded limits or category-based estimates,
not observed travel speeds; connector speeds and snapping limits are
assumptions; and turn restrictions are not fully modeled. Directed-network
unreachability can reflect graph coverage or routing limitations.

The module reports modeled estimates and evidence quality, not statistical
confidence intervals. It must not be used to diagnose, recommend treatment,
represent actual service availability, or replace local review.
