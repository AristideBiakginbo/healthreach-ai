# Health-burden data contracts and methodology

## Scope and implementation status

M2.1 adds typed health-burden contracts, a health-specific indicator catalog,
validation, conservative geography checks, deterministic read services, and
read-only API routes. M2.2 adds an explicit WHO GHO OData adapter for the
tuberculosis incidence-rate indicator.

The WHO source definition is catalogued, but this repository does not bundle
an imported WHO observation snapshot. External retrieval occurs only when an
operator explicitly runs:

```powershell
python -m scripts.ingest_who_gho_tb_incidence --context-study-area-id morocco-azilal --country-iso3 MAR
```

The study-area identifier in that command chooses the processed-data storage
namespace only. Each observation keeps the actual source geography returned
by WHO. Application startup, API reads, and UI loading do not make a WHO
request or write a data file.

## WHO indicator contract

The configured indicator is WHO GHO `MDG_0000000020`,
“Incidence of tuberculosis (per 100 000 population per year).” Its API record
dimensions are country and year; the Morocco records use `SpatialDimType =
COUNTRY`, `SpatialDim = MAR`, and `TimeDimType = YEAR`. The returned rows for
this indicator contain no age or sex dimensions.

The measure is an estimated incidence **rate**, not a count of reported cases:

- Unit: cases per 100 000 population per year.
- Numerator semantics: WHO-estimated people falling ill with new or recurrent
  tuberculosis during the reporting year.
- Denominator semantics: the population for the same country and year, as
  used in WHO's published rate. The GHO record does not provide a separate
  denominator value. HealthReach preserves the published rate and does not
  recalculate it.
- Classification: modeled estimate, not observed case notifications.
- Period: calendar year as reported by `TimeDim`.
- Bounds: the adapter preserves the original `Value`, `NumericValue`, `Low`,
  and `High` fields. WHO's TB incidence reporting describes `Low` and `High`
  as the 5th and 95th percentiles of a 95% uncertainty interval.
- Vintage: the row-level GHO `Date` is kept as a source-update timestamp and
  source-vintage label. It is not treated as a report-edition identifier.

At source verification on 23 December 2026, the Morocco endpoint returned
annual rows for 2000–2025. This describes that retrieval only; the adapter
never manufactures missing years, and future requests use exactly the rows
returned by WHO. The 2026 report describes 2025 global estimates and methods;
it also documents a new state-space method specifically applied to Thailand
and Mongolia. Do not assume that this new method was used for Morocco. Check
the country-specific methodology and technical appendix before asserting the
method behind any Morocco estimate.

The [WHO GHO OData guide](https://www.who.int/data/gho/info/gho-odata-api)
documents indicator and country filtering. The [WHO TB incidence methods
page](https://www.who.int/teams/global-programme-on-tuberculosis-and-lung-health/tb-reports/global-tuberculosis-report-2026/tb-disease-burden/1-1-tb-incidence)
describes country-level estimates, annual reporting by national ministries,
and the uncertainty intervals. The [2026 new-method
page](https://www.who.int/teams/global-programme-on-tuberculosis-and-lung-health/tb-reports/global-tuberculosis-report-2026/featured-topics/new-method-to-estimate-tb-incidence-using-tb-mortality-data)
describes a state-space model specifically for Mongolia and Thailand; its
methods must not be generalized to Morocco. See the linked technical appendix
for estimation details. WHO says TB report editions can revise estimates;
compare vintages only after reviewing their methods.

WHO copyright guidance applies. WHO publications are generally available
under CC BY-NC-SA 3.0 IGO, and commercial use requires permission. Reuse of
database/electronic-product data needs product-specific review. The catalog
therefore marks licensing as `review_required`; API access alone is not a
redistribution license. Confirm the applicable terms before publishing or
commercially using imported values.

## Geography and study-area scope

`GeographicUnit` stores the source's country and geography codes, source code
system, level, and optional boundary reference/version. It does not impose a
global administrative hierarchy. `HealthObservation` has no study-area ID:
an ingestion snapshot has a separate `context_study_area_id` solely to select
its local storage location.

The WHO TB incidence adapter accepts an ISO 3166-1 alpha-3 country code and
rejects rows whose source geography is not that country. The current Azilal
study-area configuration refers to a province-level boundary. A WHO country
record for `MAR` cannot match that boundary and is returned as unavailable for
Azilal. No country value is interpolated, allocated, or displayed as an
Azilal value. Absence of a local observation is not zero cases.

The current aggregation service permits only an exact-geography pass-through.
It rejects aggregation or downscaling unless a future implementation supplies
validated parent/child geography relationships, coverage evidence, and a
measure-specific aggregation method. Incidence rates are never averaged or
summed.

## Status, missingness, and validation

Observation status distinguishes `available`, `missing`, `suppressed`, and
`unavailable`. Available numeric zero is a value; the other statuses have no
numeric value. A period omitted by the source is reported as an unavailable
source period, not as zero.

`ValidationStatus.VALID` means that schema, identity, unit, source, and
indicator-contract checks passed. It does not establish source completeness,
representativeness, clinical validity, or operational readiness. Data quality
limitations and uncertainty remain attached to observations and their source
metadata.

## Deterministic service and future agent boundary

`app.health_burden.service` exposes typed functions for indicator discovery,
observation retrieval, one-observation summaries, availability, data gaps,
and comparability checks. They read only persisted snapshots and never call
providers. The API has the same read-only behavior. Explicit acquisition is
isolated in `app.health_burden.ingestion` and the WHO provider adapter.

These signatures and Pydantic results can later be wrapped as deterministic
agent tools such as `list_available_health_indicators`,
`get_health_burden_observations`, `summarize_health_burden`,
`report_health_data_gaps`, and `get_health_burden_context`. A future agent
must use these validated service results, cite their provenance, preserve
observed/estimated/modeled status and uncertainty, and not generate statistics
or access raw files directly. No LLM, agent, trend calculation, or M1 map layer
is implemented in this milestone.

## M2.4 multi-source ingestion and curated Moroccan datasets

M2.4 generalizes `app.health_burden.ingestion` to persist and verify SHA-256
checksums for any catalogued `source_dataset_id`, adds the controlled CSV/JSON
curated-table adapter (`app.health_burden.providers.curated_table` and
`scripts/ingest_health_burden_table.py`), and exposes context-separated queries
(`get_health_burden_context` and `GET /api/health-burden/context`) that
partition `study_area_observations`, `parent_region_observations`, and
`country_observations` without mixing or downscaling them.

Verified official Moroccan sources ingested via explicit operator CLI:

1. **Ministry of Health & Social Protection — *Santé en Chiffres 2024 VF*
   (`morocco-msps-sante-en-chiffres-2024`):**
   - `Tableau 80` (p. 106 / PDF p. 117) and `Tableau 81` (p. 107 / PDF p. 118),
     Source: DELM mandatory-notification surveillance (`observed`,
     `case_count`).
   - Exact provincial (`PROVINCE`, `MAR-ADM2-96644757` Azilal), regional
     (`REGION`, `MA-05` Béni Mellal-Khénifra), and national (`COUNTRY`, `MAR`)
     rows for tuberculosis (214 / 1,456 / 33,036), cutaneous leishmaniasis
     (381 / 672 / 3,015), measles (7 / 58 / 5,402), and meningitis (3 / 81 / 831).
   - Note: `Tableau 82` (hypertension) and `Tableau 83` (diabetes) carry an
     explicit footnote (`*Les données publiées sont celles de 2023`, SREC 2024
     incomplete) for Azilal and are excluded from 2024 tables.
2. **Ministry of Health & Social Protection / HCP — *ENPSF 2018 Principaux
   Indicateurs Régionaux* (`morocco-enpsf-2018-regional`):**
   - `Figure 3.1` (p. 16) and `Figures 3.3–3.4` (p. 17), survey-derived
     estimates (`estimated`, `proportion`, `%`).
   - Regional (`REGION`, Béni Mellal-Khénifra, sample `1,080` households across
     `54` census districts) and national (`COUNTRY`, `MAR`) values for chronic
     disease prevalence (13.8% / 21.0%), 18+ self-reported diabetes (5.0% /
     7.1%), and 18+ self-reported hypertension (8.3% / 10.2%). No provincial
     breakdown exists in ENPSF-2018; regional values are never treated as Azilal
     observations.
   - Reuse terms for both Ministry PDFs remain `review_required` pending
     explicit redistribution confirmation.
