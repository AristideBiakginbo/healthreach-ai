# Phase 5A candidate generation and routing

## Scope and status

Phase 5A establishes reproducible inputs for a future mobile-clinic
optimization model. Phase 5B.1 adds a standalone deterministic MCLP solver
over those inputs and persists its result as a separate optimization artifact.
Neither phase provides an optimization API or user interface. Candidate
points are hypothetical and are not verified sites. Nothing in this module
establishes parking, land access, ownership, permission, safety, clinic
capacity, or operational feasibility.

## Baseline selection and provenance

Every candidate set names one persisted accessibility `analysis_id`. The
baseline contract captures its exact facility selection, analysis parameters,
creation time, source dataset checksums, cell-output checksum, source road
CRS, and configured study-area metric CRS. For Azilal the initial approved
baseline is `903d2fe3b226391c4d92effa`, which selected 10 mapped hospitals
from 56 mapped healthcare features. This does not imply that facilities are
operational or capacity-verified.

The captured cell GeoParquet is copied to
`data/processed/<study-area-id>/optimization/baselines/<analysis-id>/`.
Existing accessibility files are read only. A captured baseline remains
selectable after a later analysis replaces the current Phase 3 output, but only
while its original source dataset checksums still match. If sources change,
the service refuses to mix the saved analysis with a different road, facility,
or population configuration.

The contract distinguishes the original Phase 3 `source_created_at` from the
snapshot `captured_at`. The current Phase 3 analysis artifact has its own
`created_at`; it is not substituted for either timestamp. For the captured
Azilal baseline, those recorded values are 2026-12-20 21:15:38 UTC
(`source_created_at`) and 22:58:19 UTC (`captured_at`); the current analysis
metadata reports 23:18:38 UTC (`created_at`). The current cell artifact has the
same checksum as the captured snapshot. The repository does not record a
separate restoration-event timestamp, and the current `created_at` alone does
not independently establish when or why a recovery occurred. No restoration
time is inferred or fabricated.

## Coordinate reference systems

Road graph node `x/y` coordinates must have an embedded GraphML CRS or a CRS
declared by the road dataset catalog. Unknown and conflicting CRSs are
rejected; coordinate magnitudes are never used to guess the CRS. The loader
transforms node coordinates to EPSG:4326 for consistent interchange. It does
not alter directed edges, lengths, or edge travel-time weights.

Snapping and clustering transform WGS84 coordinates into the selected
study-area `projected_crs`, which must be projected and use metres on both
horizontal axes. Candidate artifacts record both the source graph CRS and
metric CRS. If nearest nodes are within `1e-6` metres of the same distance,
snapping resolves the tie using the lexically smallest stable graph node ID;
the maximum snap distance is still applied to the selected node.

## Candidate generation

For the selected threshold `T`, candidate-generation demand contains valid,
positive-population cells that were:

- Reachable in the baseline but with modeled total time greater than `T`; or
- Snapped to the road graph but network-unreachable in the baseline.

Cells already reachable within `T` are excluded from this candidate-generation
pool. Unsnapped or unconnected cells are retained in exclusion counts and are
not used as routable candidate anchors. Observed zero population is counted
separately. Missing/invalid values and inconsistent baseline states are
rejected rather than interpreted as zero.

Demand coordinates come from the persisted Phase 3 cell coordinates. The
generator uses deterministic farthest-first initialization followed by
population-weighted k-medoids in the metric CRS. Each final anchor is an
existing demand cell minimizing the sum of population-weighted Euclidean
distances within its cluster. Stable cell-ID tie-breaking makes identical
inputs and parameters reproducible. K-medoids may stop at the recorded
iteration limit; the chosen limit and method version are persisted.

Each medoid is snapped with the same nearest-road-node abstraction and a
configured maximum snap distance. The candidate point is the graph node when
snapping succeeds; its anchor-cell coordinates and snap distance are retained.
Multiple medoids snapped to one graph node are deduplicated by retaining the
candidate with greatest supported population, then the lexically earliest
anchor ID. An optional minimum spacing is applied in the metric CRS; candidates
excluded by snapping, duplicate node, or spacing remain in the artifact with
explicit ineligibility reasons. Candidate-pool size is required input, and
spacing is optional input; no production defaults are asserted without
benchmarking and review.
The recorded `network_component_id` groups nodes by weak connectivity only;
it ignores edge direction and must not be used to infer candidate-to-demand
reachability.

Supporting demand-cell IDs and population values are persisted as a separate
relation. Candidate geometries are stored once in GeoParquet; support and
routing tables reference stable cell IDs rather than copying cell geometries.
Support population is the population assigned to a Euclidean clustering
medoid before road snapping. It is not population covered or reachable from
that candidate. Candidate snapping can move a medoid, and network barriers or
directed restrictions can separate supported cells from the resulting site;
only the candidate-to-demand routing relation represents modeled network
reachability.

## Sparse candidate-to-demand routing

Phase 3 models travel from demand to facilities. For each candidate, Phase 5A
starts Dijkstra at the candidate graph node in the reversed directed graph.
This is mathematically equivalent to a demand-to-candidate route in the
original graph and preserves one-way restrictions. For parallel directed
edges, NetworkX's weighted `MultiDiGraph` routing uses the minimum
`travel_time_s` transition, matching Phase 3 behavior.

For a reachable pair:

```text
network_time_s = shortest directed road-network time
candidate_connector_time_s = candidate_snap_distance_m / connector_speed_mps
demand_connector_time_s = demand_snap_distance_m / connector_speed_mps
total_time_s = network_time_s
             + candidate_connector_time_s
             + demand_connector_time_s
```

Fractional seconds are retained. The candidate relation is sparse and stores
reachable pairs only. A per-candidate completion record covers the known
eligible demand universe. For a snapped demand cell, an absent relation means
unreachable only when that candidate's routing is marked complete. Otherwise
it is uncomputed. Unsnapped demand is classified separately and is never
treated as zero-time or as a completed network route.

The relation universe is the positive-population, baseline-not-demonstrated,
snapped demand set used for candidate generation. Cells already demonstrated
within the baseline threshold are not part of this relation. The Phase 5B.1
solver combines candidate routes with the same captured baseline and rejects
artifacts with inconsistent provenance.

## Phase 5B.1 maximum-coverage solver

The standalone solver accepts `p`, a threshold in seconds, and one explicit
baseline, candidate-set, and routing-relation identity. It uses binary
candidate variables `x_j` and demand-coverage variables `y_i`:

```text
maximize    sum_i population_i * y_i
subject to  y_i <= sum_(j can reach i within threshold) x_j   for every demand i
            sum_j x_j <= p
            x_j, y_i in {0, 1}
```

Only newly covered modeled population contributes to the objective. Baseline
cells reachable within the requested threshold are excluded from marginal
gain, and each eligible demand cell contributes at most once regardless of
how many selected candidates reach it. Population coverage percentages use
the sum of baseline cell populations as their denominator; relative gain
against baseline coverage is reported separately and is unavailable when
baseline coverage is zero.

The candidate artifact's routing universe excludes cells already demonstrated
within its candidate-generation threshold. To avoid silently omitting demand,
the solver rejects scenario thresholds below that generation threshold. It
also rejects routing when any eligible candidate is uncomputed; a sparse
absent pair is treated as unreachable only for a candidate whose completion
record confirms full routing over the demand universe. Completed route
times retain fractional seconds and are compared inclusively against the
requested threshold.

The solver uses SciPy's binary `milp` interface with its HiGHS backend and
requires an optimum before returning a solution. It selects at most `p` sites,
so `p` may exceed the available eligible candidates and zero-gain cases may
return fewer than `p` sites. Results include coordinates, explicit coverage
denominators, source checksums, solver metadata, and the baseline/candidate/
routing IDs. The solver has a strict read-only compatibility validator for
persisted v1 routing artifacts; the Phase 5A v2 loader remains unchanged.
Result artifacts are immutable and checksummed under
`data/processed/<study-area-id>/optimization/solutions/`. These are modeled
planning estimates only; no candidate is represented as an operationally
feasible clinic site.

## Persistence and reproducibility

Artifacts live below:

```text
data/processed/<study-area-id>/optimization/
  baselines/<analysis-id>/
  candidate-sets/<candidate-set-id>/
  routing-relations/<routing-id>/
```

Candidate and routing IDs are deterministic hashes of their baseline,
checksums, parameters, algorithm versions, and routing scope. Parquet files
have SHA-256 checksums in their manifests and are validated on reload.
Manifests record study-area and baseline IDs, source checksums, road source
and normalized CRS, metric CRS, parameters, model versions, creation times,
and candidate/routing completeness counts. Routing manifests also bind the
canonical candidate/support inputs and demand inputs to separate SHA-256
content digests, record the road graph source checksum, baseline
connector-speed assumption, threshold, routing algorithm version, and
candidate/demand/completion counts. Reload checks these values against the
provided baseline contract and candidate set, then verifies each connector
time from its recorded snap distance and the baseline connector speed.

These checksums detect accidental corruption and consistency mismatches; they
do not authenticate an artifact or protect against an actor who can rewrite
both the data and its manifest. No signing key or separate trusted checksum
store is used. Reload does not rerun shortest-path computation over the full
road graph. Instead, it validates stored routes against their candidate,
demand, baseline, algorithm, and graph-source provenance so the computation
can be reproduced or audited from the captured inputs. A source checksum
identifies the recorded graph file, but by itself does not prove that a
particular route is semantically correct. A deterministic artifact already
on disk is validated and reused; conflicting output is rejected rather than
overwritten.

## Performance and limitations

The real Azilal graph contains 441,160 nodes and 525,488 directed edges. A
bounded exploratory run used the 30-minute baseline threshold, requested
candidate counts of 1, 2, and 4, a 2,000 m maximum candidate snap distance, no
minimum spacing, 10 medoid iterations, and EPSG:32629. It used the captured
hospital-only baseline and its 1,172 eligible routable demand cells. These
settings describe that benchmark only; none is a production default.

Weighted medoid updates calculate pairwise distances within each cluster.
For `N` eligible demand cells, a medoid update has worst-case `O(N^2)` time;
chunking bounds the temporary distance matrix to the chunk size times the
largest cluster, but not the total computation. Assignment work is `O(NK)`
per iteration for `K` medoids. Candidate preprocessing also transforms all
`V` graph nodes, builds a nearest-node index, and computes weak components
across the graph (`O(V + E)` for components, with `E` directed edges). Routing
per selected candidate performs a directed shortest-path search over the
graph and scans the eligible demand cells to materialize reachable pairs.
Memory and runtime therefore depend on graph size, candidate count, demand
count, and connectivity.

The bounded candidate-count experiment is not evidence of production
scalability: it covered one study area, one baseline threshold, three small
candidate counts, and 1,172 eligible demand cells. It does not characterize
larger demand sets, other graph topologies, multiple study areas, peak process
RSS, or sustained workloads. Benchmark timing and memory measurements are not
stored in the artifact manifests. No production-scale limits or scalability
guarantee are inferred from this run or from small synthetic tests.

Road travel times are modeled from Phase 3 edge speeds and connector
assumptions, not observed traffic. Network connectivity and nearest-node
snapping do not establish actual access to a road, facility suitability, site
permission, or service availability. Results are screening and planning
inputs only, not clinical advice or proof of health-care access.
