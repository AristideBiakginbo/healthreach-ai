# Accessibility demonstration methodology note

## Indicator

The accessibility indicator measures **modeled geographic accessibility**: the
share of eligible modeled population that can reach at least one included,
mapped healthcare facility within a specified modeled driving time. It does not
measure confirmed medical deprivation, clinical outcomes, actual healthcare
service availability, facility capacity, patient access, or real-world service
utilization.

## Demonstration baseline

| Item | Current verified value |
| --- | --- |
| Study area | Azilal, Morocco (ADM2; geographic boundary reference `MAR-ADM2-96644757`) |
| Analysis ID | `509765be7a5c440a003990f7` |
| Analysis timestamp | `2026-12-24T13:55:46.508867+00:00` |
| Included facility categories | `clinic`, `doctor`, `hospital` |
| Included mapped facilities | 56 (13 clinics, 33 doctors, 10 hospitals in the mapped source data) |
| Travel mode | Driving |
| Travel-time threshold | 30 minutes |
| Population dataset | WorldPop 2025 population raster |
| Population denominator | 472,370.22970271856 modeled people in eligible positive-population cells |
| Population within the modeled threshold | 141,023.13785383105 modeled people |
| Coverage | 29.85436612772624% |
| Population outside the modeled 30-minute accessibility threshold | 331,347.0918488875 modeled people (70.14563387227376% of the denominator) |
| Modeled metric CRS | EPSG:32629 |
| Connector speed | 1.4 m/s; snapping limit 5,000 m for population and facilities |

The complement is the denominator minus the covered population. It includes
210,887.72048252076 modeled people reachable only beyond 30 minutes,
120,012.51136483252 with no route demonstrated, and 446.86000153422356 whose
demand point could not be connected. It is reported as **population outside
the modeled 30-minute accessibility threshold**, not as confirmed absence of
healthcare or confirmed medical deprivation.

The numerator, percentage, denominator and four mutually exclusive components
were independently reconciled from the persisted 1,460-row cell GeoParquet
without running accessibility. The source-file checksums, legacy configuration
fingerprint and analysis IDs agree across the persisted JSON metadata, summary
and cell outputs. The source raster quality record reports
472,370.21875 before the processed-cell allocation; the coverage denominator is
the sum of eligible processed cell values (472,370.22970271856), which
reconciles to the numerator and percentage. The difference between these
reported population aggregates is retained rather than hidden.

## Calculation method

The configured method applies road-category travel speeds (with valid
`maxspeed` values used where available), projects demand and facilities to the
study-area metric CRS, snaps them to the road graph within the stated limits,
and adds off-network connector time at 1.4 m/s. A reversed directed graph and
multi-source Dijkstra from eligible facility nodes estimate time to each demand
node. Coverage is:

```text
100 * sum(population for reachable cells with total time <= 30 minutes)
    / sum(population for all eligible positive-population cells)
```

Modeled node codes are `healthreach-accessibility-v3`. Eligible source pixel
values are retained without fractional area weighting; network-unreachable and
unsnapped demand remain in the denominator. Thresholds, snapping, connector
speed and road-category speeds are planning assumptions, not universal clinical
or regulatory standards.

## Facility-scope decision

The existing documentation defines the application default: when a study area
has no configured category restriction, all distinct mapped facility categories
in that dataset are included. It does not record an institutional clinical
decision that doctors, clinics and hospitals are the preferred service scope.
The current all-three-category configuration is therefore preserved and
labelled explicitly for the demonstration; this is not a claim that including
hospitals is methodologically mandatory or that the earlier clinic-plus-doctor
selection was wrong. Facility scope should be agreed with the institution
before operational use.

## Limitations

- WorldPop values are modeled population estimates, not a census or observed
  patient counts. Population allocation uses full eligible cell values.
- OpenStreetMap facility and road coverage is community-maintained and may be
  incomplete. A mapped location does not verify operational status, staffing,
  capacity, affordability, service quality, or clinical suitability.
- Travel times are modeled from road-category assumptions and available speed
  limits, not observed traffic. Turn restrictions are not fully modeled.
- Snapping limits, connector speed and the 30-minute threshold are explicit
  modeling assumptions. Network unreachability can reflect graph coverage or
  routing limitations as well as geography.
- This is a single-polygon ADM2 screening baseline. It does not support
  administrative subarea rankings or causal/clinical claims.
- The current artifact predates the result-affecting fingerprint v2 schema. Its
  checksums and legacy configuration-fingerprint v1 are verified, but the
  run-specific result fingerprint is **unavailable** and has not been
  fabricated or backfilled into the artifact. At the time of this review the
  active artifact is the only accessible Azilal baseline; the earlier
  46-facility artifact is unavailable and is not recreated or claimed to be
  reproducible.

## Documentation use

Present these values together with the analysis ID and timestamp above. Do not
claim the modeled coverage as actual healthcare service coverage, and do not
describe the complement as confirmed medical deprivation. See
[`accessibility-provenance-review.md`](./accessibility-provenance-review.md)
for the full evidence, fingerprint audit and validation record.
