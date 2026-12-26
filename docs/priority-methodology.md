# Health Priority Intelligence Methodology (M3.1)

## Purpose

The Health Priority Engine (`app/priority/engine.py`) computes a deterministic,
explainable priority score (`0–100`, where higher means greater investigation
priority) without mixing geographic levels or fabricating missing dimensions.

## Dimensions and Formula

```text
Priority Score = sum(effective_weight_d * normalized_score_d)
```

1. **Health burden (`health_burden`, default weight `0.30`):**
   - Uses only exact study-area-level validated observations (`get_health_burden_context`).
   - Parent-region and country observations are never downscaled into local scores.
   - Normalized via `min(100, 100 * value / burden_reference_max)` (default `1,000`).
2. **Population exposure (`population_exposure`, default weight `0.20`):**
   - Uses persisted, freshness-checked `accessibility-summary.json` (`total_valid_population - covered_population`).
   - Normalized via `min(100, 100 * exposed_population / exposure_reference_population)`.
3. **Accessibility gap (`accessibility_gap`, default weight `0.35`):**
   - Uses `100 - modeled coverage percent` at the requested threshold from current `accessibility-summary.json`.
4. **Healthcare capacity deficit (`capacity_deficit`, default weight `0.15`):**
   - Requires verified operational/capacity values in `facilities.geojson`.
   - When only mapped OSM coordinates exist (e.g., Azilal), this dimension is marked `unavailable` rather than assuming zero capacity.

Accessibility inputs must pass source-checksum and provenance verification, and
the summary and metadata must carry the same analysis ID, study-area scope and
algorithm version. The Health Priority views show the accessibility analysis
context (including facility scope, denominator, coverage, modeled threshold
complement, analysis ID and timestamp) beside the derived dimensions. A
legacy configuration fingerprint is identified as v1; its run-specific
result-affecting fingerprint v2 is shown as unavailable when the artifact
predates that schema. It is not recomputed or backfilled into old artifacts.

## Partial vs. Complete Scores

- When `allow_partial=False` and any dimension is unavailable or stale, `overall_score` is `None`.
- When `allow_partial=True` (default), weights are re-normalized over available dimensions, `is_partial_score=True`, `missing_dimensions` is explicitly listed, and partial scores are flagged as non-comparable to complete scores.

## Weight Sensitivity

The service also provides reproducible preset weight scenarios for burden emphasis,
accessibility emphasis, and capacity emphasis. Sensitivity scores use the same
persisted inputs and expose missing dimensions independently. Differences are
methodological sensitivity, not clinical effects or predicted outcomes.
