# Accessibility methodology

## Scope

Phase 3 computes modeled driving accessibility from mapped population cells
to mapped healthcare facilities. It does not establish actual availability,
affordability, service quality, capacity, or clinical suitability.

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

## Travel-time weight

For each edge:

```text
travel_time_s = 3.6 * length_m / speed_kmh
```

Numeric and mph `maxspeed` values are parsed when valid. Missing or invalid
values use the configured road-category speed profile. Nodata/NaN values are
not interpreted as zero.

## Snapping

Population and facility coordinates are projected to a dynamically selected
metric UTM zone. A SciPy `cKDTree` associates coordinates with road nodes.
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

Thresholds of 15, 30, 45, 60, 90, and 120 minutes are planning assumptions,
not universal clinical standards.

Unreachable and unsnapped population remain in the denominator.

When reachable cells are reported, results include population-weighted mean,
median, 25th, 75th, and 90th percentile travel time. Coverage is also grouped
into 0-15, 15-30, 30-45, 45-60, 60-90, 90-120, and over-120 minute intervals.

## Caching and invalidation

The service uses a bounded in-memory cache for threshold-independent routing.
The cache key includes source dataset fingerprints, facility filtering,
snapping settings, connector speed, and the study-area identifier. Threshold
changes reuse computed travel-time results. Modified source files invalidate
the matching cached analysis.

## Current Azilal run

Measured and persisted values include:

- 1,460 positive population demand cells
- 472,370.2297 modeled population
- 446.86 unsnapped population
- 56 snapped mapped facilities
- 351,910.86 reachable population
- 120,012.51 unreachable population
- 74.496% coverage at 120 minutes

These values describe the graph and modeled assumptions, not real-world
healthcare deprivation or service availability.
