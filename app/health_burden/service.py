"""Deterministic, read-only health-burden queries over persisted snapshots."""

import pycountry

from app.data_engineering.catalog import get_study_area, list_study_areas
from app.health_burden.catalog import (
    WHO_TB_INCIDENCE_INDICATOR_ID,
    get_indicator,
    load_health_burden_catalog,
)
from app.health_burden.ingestion import load_snapshot, snapshot_paths
from app.health_burden.schemas import (
    AvailabilityStatus,
    ComparabilityResult,
    DataGap,
    GeographyType,
    HealthBurdenContextResponse,
    HealthBurdenStatusResponse,
    HealthDataGapReport,
    HealthObservation,
    HealthObservationSnapshot,
    IndicatorAvailability,
    IndicatorListResponse,
    ObservationQueryResponse,
    ObservationStatus,
    ObservationSummaryResponse,
    ServiceAvailability,
    SourceDataset,
    TemporalTrendResponse,
    TrendPoint,
    ValidationStatus,
)


def observation_matches_study_area(
    observation: HealthObservation,
    study_area_id: str,
) -> bool:
    """Match only the configured boundary or an unambiguous country-wide scope."""

    area = get_study_area(study_area_id)
    if area is None or observation.geographic_unit.country_iso2 != area.iso_country_code:
        return False
    boundary_reference = area.geographic_boundary_reference
    if boundary_reference:
        return observation.geographic_unit.boundary_reference == boundary_reference
    if area.administrative_level is not None or area.administrative_region is not None:
        return False
    return observation.geographic_unit.geography_type == GeographyType.COUNTRY


def _read_latest_snapshots(
    study_area_id: str | None,
) -> tuple[list[HealthObservationSnapshot], bool]:
    contexts: tuple[str, ...]
    if study_area_id is not None:
        if get_study_area(study_area_id) is None:
            raise ValueError(f"unknown study area: {study_area_id}")
        contexts = (study_area_id,)
    else:
        contexts = tuple(area.study_area_id for area in list_study_areas())

    latest_by_context_source: dict[tuple[str, str], HealthObservationSnapshot] = {}
    found_snapshot = False
    for context in contexts:
        for path in snapshot_paths(context):
            found_snapshot = True
            snapshot = load_snapshot(path)
            key = (context, snapshot.source_dataset_id)
            existing = latest_by_context_source.get(key)
            if existing is None or snapshot.extracted_at > existing.extracted_at:
                latest_by_context_source[key] = snapshot
    return list(latest_by_context_source.values()), found_snapshot


def _all_latest_observations(study_area_id: str | None) -> tuple[list[HealthObservation], bool]:
    snapshots, found_snapshot = _read_latest_snapshots(study_area_id)
    by_observation_id: dict[str, HealthObservation] = {}
    for snapshot in snapshots:
        for observation in snapshot.observations:
            previous = by_observation_id.get(observation.observation_id)
            if previous is not None and previous != observation:
                raise RuntimeError(
                    "conflicting imported records share observation ID "
                    f"{observation.observation_id}"
                )
            by_observation_id[observation.observation_id] = observation
    return list(by_observation_id.values()), found_snapshot


def _source_provenance(source_dataset_ids: set[str]) -> tuple[SourceDataset, ...]:
    catalog = load_health_burden_catalog()
    return tuple(
        source
        for source in catalog.sources
        if source.source_dataset_id in source_dataset_ids
    )


def _validate_scope(
    study_area_id: str | None,
    country_iso2: str | None,
) -> str:
    if (study_area_id is None) == (country_iso2 is None):
        raise ValueError("provide exactly one of study_area_id or country_iso2")
    if study_area_id is not None:
        if get_study_area(study_area_id) is None:
            raise ValueError(f"unknown study area: {study_area_id}")
        return study_area_id
    assert country_iso2 is not None
    country = pycountry.countries.get(alpha_2=country_iso2.strip().upper())
    if country is None:
        raise ValueError("country_iso2 must be an assigned ISO 3166-1 alpha-2 code")
    alpha_2 = getattr(country, "alpha_2", None)
    if not isinstance(alpha_2, str):
        raise ValueError("country_iso2 must be an assigned ISO 3166-1 alpha-2 code")
    return alpha_2


def get_health_burden_observations(
    *,
    study_area_id: str | None = None,
    country_iso2: str | None = None,
    indicator_id: str | None = None,
    condition_id: str | None = None,
    geographic_code: str | None = None,
    geography_type: GeographyType | None = None,
    start_year: int | None = None,
    end_year: int | None = None,
    source_vintage: str | None = None,
    offset: int = 0,
    limit: int = 200,
) -> ObservationQueryResponse:
    """Retrieve stored observations; this function never performs external requests."""

    _validate_scope(study_area_id, country_iso2)
    if indicator_id is not None and get_indicator(indicator_id) is None:
        raise ValueError(f"unknown health indicator: {indicator_id}")
    if start_year is not None and end_year is not None and end_year < start_year:
        raise ValueError("end_year must not precede start_year")
    if offset < 0 or limit < 1 or limit > 1000:
        raise ValueError("offset must be nonnegative and limit must be between 1 and 1000")

    observations, found_snapshot = _all_latest_observations(study_area_id)
    if country_iso2 is not None:
        country = pycountry.countries.get(alpha_2=country_iso2.strip().upper())
        assert country is not None
        observations = [
            item for item in observations
            if item.geographic_unit.country_iso2 == country.alpha_2
        ]
    if study_area_id is not None:
        observations = [
            item for item in observations
            if observation_matches_study_area(item, study_area_id)
        ]
    if indicator_id is not None:
        observations = [item for item in observations if item.indicator_id == indicator_id]
    if condition_id is not None:
        observations = [item for item in observations if item.condition_id == condition_id]
    if geographic_code is not None:
        code = geographic_code.strip().upper()
        observations = [
            item for item in observations
            if item.geographic_unit.source_geography_code == code
        ]
    if geography_type is not None:
        observations = [
            item for item in observations
            if item.geographic_unit.geography_type == geography_type
        ]
    if start_year is not None:
        observations = [
            item for item in observations
            if item.period.start_date.year >= start_year
        ]
    if end_year is not None:
        observations = [
            item for item in observations
            if item.period.start_date.year <= end_year
        ]
    if source_vintage is not None:
        observations = [
            item for item in observations if item.source_vintage == source_vintage
        ]
    observations.sort(
        key=lambda item: (
            item.indicator_id,
            item.geographic_unit.geographic_unit_id,
            item.period.start_date,
        )
    )

    total_count = len(observations)
    page = observations[offset : offset + limit]
    source_ids = {item.source_dataset_id for item in observations}
    if indicator_id is not None:
        indicator = get_indicator(indicator_id)
        if indicator is not None:
            source_ids.add(indicator.source_dataset_id)
    provenance = _source_provenance(source_ids)
    if not observations:
        reason = (
            "No observation matches the exact configured study-area geography. "
            "Country-level values are not downscaled to local areas."
            if study_area_id is not None
            else (
                "No matching snapshot has been explicitly ingested; absence is not zero."
                if not found_snapshot
                else (
                    "No source observation matches the requested filters; "
                    "absence is not zero."
                )
            )
        )
        return ObservationQueryResponse(
            status=ServiceAvailability.UNAVAILABLE,
            observations=(),
            total_count=0,
            offset=offset,
            limit=limit,
            source_provenance=provenance,
            reason=reason,
        )

    if not any(item.status == ObservationStatus.AVAILABLE for item in observations):
        return ObservationQueryResponse(
            status=ServiceAvailability.INSUFFICIENT_DATA,
            observations=tuple(page),
            total_count=total_count,
            offset=offset,
            limit=limit,
            source_provenance=provenance,
            reason="The source returned no usable numeric observations for these filters.",
        )
    return ObservationQueryResponse(
        status=ServiceAvailability.AVAILABLE,
        observations=tuple(page),
        total_count=total_count,
        offset=offset,
        limit=limit,
        source_provenance=provenance,
    )


def list_available_health_indicators(
    *,
    study_area_id: str | None = None,
    country_iso2: str | None = None,
) -> IndicatorListResponse:
    """List catalogued indicators and their persisted availability for a scope."""

    if study_area_id is not None or country_iso2 is not None:
        _validate_scope(study_area_id, country_iso2)
    catalog = load_health_burden_catalog()
    all_observations, _ = _all_latest_observations(study_area_id)
    if country_iso2 is not None:
        country = pycountry.countries.get(alpha_2=country_iso2.strip().upper())
        assert country is not None
        all_observations = [
            item for item in all_observations
            if item.geographic_unit.country_iso2 == country.alpha_2
        ]
    if study_area_id is not None:
        all_observations = [
            item for item in all_observations
            if observation_matches_study_area(item, study_area_id)
        ]

    scoped = study_area_id is not None or country_iso2 is not None
    result: list[IndicatorAvailability] = []
    for indicator in catalog.indicators:
        matches = [
            item for item in all_observations
            if item.indicator_id == indicator.indicator_id
            and item.status == ObservationStatus.AVAILABLE
        ]
        if matches:
            status = AvailabilityStatus.AVAILABLE
            reason = None
        elif scoped:
            status = (
                AvailabilityStatus.UNAVAILABLE
                if study_area_id is not None
                else AvailabilityStatus.SOURCE_IDENTIFIED
            )
            reason = (
                "No observation is available for this exact geography. "
                "A broader geography is not treated as a local observation."
                if study_area_id is not None
                else (
                    "The source supports this country-level scope, but no "
                    "matching snapshot has been ingested."
                )
            )
        else:
            status = AvailabilityStatus.SOURCE_IDENTIFIED
            reason = "The source is catalogued; no snapshot is loaded by this unscoped listing."
        result.append(
            IndicatorAvailability(
                indicator=indicator,
                status=status,
                observation_count=len(matches),
                reason=reason,
            )
        )
    response_status = (
        ServiceAvailability.AVAILABLE
        if any(item.status == AvailabilityStatus.AVAILABLE for item in result)
        else ServiceAvailability.UNAVAILABLE
        if scoped
        else ServiceAvailability.AVAILABLE
    )
    return IndicatorListResponse(
        status=response_status,
        indicators=tuple(result),
        source_provenance=catalog.sources,
    )


def summarize_health_burden_observation(
    *,
    study_area_id: str | None = None,
    country_iso2: str | None = None,
    indicator_id: str = WHO_TB_INCIDENCE_INDICATOR_ID,
    geographic_code: str | None = None,
    geography_type: GeographyType | None = None,
    year: int | None = None,
) -> ObservationSummaryResponse:
    """Return one source observation; no multi-year or multi-geography summary is inferred."""

    result = get_health_burden_observations(
        study_area_id=study_area_id,
        country_iso2=country_iso2,
        indicator_id=indicator_id,
        geographic_code=geographic_code,
        geography_type=geography_type,
        start_year=year,
        end_year=year,
    )
    if result.status != ServiceAvailability.AVAILABLE:
        return ObservationSummaryResponse(
            status=result.status,
            source_provenance=result.source_provenance,
            reason=result.reason,
        )
    if len(result.observations) != 1:
        return ObservationSummaryResponse(
            status=ServiceAvailability.INSUFFICIENT_DATA,
            source_provenance=result.source_provenance,
            reason="A summary requires exactly one matching observation.",
        )
    return ObservationSummaryResponse(
        status=ServiceAvailability.AVAILABLE,
        observation=result.observations[0],
        source_provenance=result.source_provenance,
    )


def get_health_burden_status(
    *,
    indicator_id: str = WHO_TB_INCIDENCE_INDICATOR_ID,
    study_area_id: str | None = None,
    country_iso2: str | None = None,
) -> HealthBurdenStatusResponse:
    """Report source-backed availability for a configured area or country."""

    _validate_scope(study_area_id, country_iso2)
    indicator = get_indicator(indicator_id)
    if indicator is None:
        raise ValueError(f"unknown health indicator: {indicator_id}")
    results = get_health_burden_observations(
        study_area_id=study_area_id,
        country_iso2=country_iso2,
        indicator_id=indicator_id,
    )
    if results.status == ServiceAvailability.AVAILABLE:
        return HealthBurdenStatusResponse(
            status=ServiceAvailability.AVAILABLE,
            study_area_id=study_area_id,
            country_iso2=country_iso2.upper() if country_iso2 else None,
            indicator_id=indicator_id,
            observation_count=results.total_count,
            source_status=AvailabilityStatus.AVAILABLE,
            source_provenance=results.source_provenance,
        )
    if results.status == ServiceAvailability.INSUFFICIENT_DATA:
        status = ServiceAvailability.INSUFFICIENT_DATA
        source_status = AvailabilityStatus.INSUFFICIENT_DATA
    else:
        status = ServiceAvailability.UNAVAILABLE
        source_status = (
            AvailabilityStatus.SOURCE_IDENTIFIED
            if country_iso2 is not None
            else AvailabilityStatus.UNAVAILABLE
        )
    return HealthBurdenStatusResponse(
        status=status,
        study_area_id=study_area_id,
        country_iso2=country_iso2.upper() if country_iso2 else None,
        indicator_id=indicator_id,
        observation_count=results.total_count,
        source_status=source_status,
        source_provenance=results.source_provenance,
        reason=results.reason,
    )


def report_health_data_gaps(
    *,
    indicator_id: str = WHO_TB_INCIDENCE_INDICATOR_ID,
    study_area_id: str | None = None,
    country_iso2: str | None = None,
    geographic_code: str | None = None,
    geography_type: GeographyType | None = None,
    start_year: int,
    end_year: int,
) -> HealthDataGapReport:
    """Report absent source periods explicitly without representing them as zero."""

    _validate_scope(study_area_id, country_iso2)
    if end_year < start_year:
        raise ValueError("end_year must not precede start_year")
    if end_year - start_year > 200:
        raise ValueError("requested gap period cannot exceed 201 years")
    if get_indicator(indicator_id) is None:
        raise ValueError(f"unknown health indicator: {indicator_id}")

    result = get_health_burden_observations(
        study_area_id=study_area_id,
        country_iso2=country_iso2,
        indicator_id=indicator_id,
        geographic_code=geographic_code,
        geography_type=geography_type,
        start_year=start_year,
        end_year=end_year,
    )
    expected = tuple(str(year) for year in range(start_year, end_year + 1))
    if result.status == ServiceAvailability.UNAVAILABLE:
        return HealthDataGapReport(
            status=ServiceAvailability.UNAVAILABLE,
            indicator_id=indicator_id,
            expected_periods=expected,
            source_provenance=result.source_provenance,
            reason=result.reason,
        )

    by_year = {item.period.start_date.year: item for item in result.observations}
    available = tuple(
        str(year)
        for year in range(start_year, end_year + 1)
        if year in by_year and by_year[year].status == ObservationStatus.AVAILABLE
    )
    gaps = tuple(
        DataGap(
            period_label=str(year),
            status=(
                by_year[year].status
                if year in by_year
                else ObservationStatus.UNAVAILABLE
            ),
            reason=(
                "The source explicitly marked this period unavailable."
                if year in by_year
                else "No source record for this period was present in the latest imported snapshot."
            ),
        )
        for year in range(start_year, end_year + 1)
        if year not in by_year or by_year[year].status != ObservationStatus.AVAILABLE
    )
    return HealthDataGapReport(
        status=ServiceAvailability.AVAILABLE,
        indicator_id=indicator_id,
        geographic_unit=(
            result.observations[0].geographic_unit if result.observations else None
        ),
        expected_periods=expected,
        available_periods=available,
        gaps=gaps,
        source_provenance=result.source_provenance,
    )


def check_observations_comparable(
    left: HealthObservation,
    right: HealthObservation,
) -> ComparabilityResult:
    """Check semantic and geographic compatibility without calculating a trend."""

    checks = (
        (left.status == ObservationStatus.AVAILABLE, "left observation is not available"),
        (right.status == ObservationStatus.AVAILABLE, "right observation is not available"),
        (
            left.validation_status == ValidationStatus.VALID,
            "left observation has not passed validation",
        ),
        (
            right.validation_status == ValidationStatus.VALID,
            "right observation has not passed validation",
        ),
        (left.indicator_id == right.indicator_id, "indicator definitions differ"),
        (left.condition_id == right.condition_id, "conditions differ"),
        (left.unit == right.unit, "units differ"),
        (
            left.numerator_semantics == right.numerator_semantics,
            "numerator definitions differ",
        ),
        (
            left.denominator_semantics == right.denominator_semantics,
            "denominator definitions differ",
        ),
        (
            left.statistic_classification == right.statistic_classification,
            "statistic classifications differ",
        ),
        (
            left.source_dataset_id == right.source_dataset_id,
            "source datasets differ",
        ),
        (
            left.source_vintage is not None
            and left.source_vintage == right.source_vintage,
            "source vintages are missing or differ",
        ),
        (
            left.geographic_unit.geography_type == right.geographic_unit.geography_type
            and left.geographic_unit.source_geography_level
            == right.geographic_unit.source_geography_level,
            "geographic levels differ",
        ),
        (
            left.period.period_type == right.period.period_type,
            "reporting period types differ",
        ),
        (left.strata == right.strata, "observation strata differ"),
    )
    failed = [reason for passed, reason in checks if not passed]
    source_ids = {left.source_dataset_id, right.source_dataset_id}
    provenance = _source_provenance(source_ids)
    catalog_source_ids = {source.source_dataset_id for source in provenance}
    if source_ids.difference(catalog_source_ids):
        failed.append("one or more source datasets are not catalogued")
    return ComparabilityResult(
        comparable=not failed,
        reason=(
            "Observations have compatible definitions, source vintage, and geographic level."
            if not failed
            else "; ".join(failed)
        ),
        source_provenance=provenance,
    )


def get_health_burden_context(
    *,
    study_area_id: str,
    indicator_id: str | None = None,
    condition_id: str | None = None,
    start_year: int | None = None,
    end_year: int | None = None,
) -> HealthBurdenContextResponse:
    """Return study-area, parent-region, and country observations strictly separated."""

    area = get_study_area(study_area_id)
    if area is None:
        raise ValueError(f"unknown study area: {study_area_id}")
    if indicator_id is not None and get_indicator(indicator_id) is None:
        raise ValueError(f"unknown health indicator: {indicator_id}")
    if start_year is not None and end_year is not None and end_year < start_year:
        raise ValueError("end_year must not precede start_year")

    observations, _ = _all_latest_observations(study_area_id)
    if indicator_id is not None:
        observations = [item for item in observations if item.indicator_id == indicator_id]
    if condition_id is not None:
        observations = [item for item in observations if item.condition_id == condition_id]
    if start_year is not None:
        observations = [
            item for item in observations if item.period.start_date.year >= start_year
        ]
    if end_year is not None:
        observations = [
            item for item in observations if item.period.start_date.year <= end_year
        ]

    def _sort_key(item: HealthObservation) -> tuple[str, str, object]:
        return (
            item.indicator_id,
            item.geographic_unit.geographic_unit_id,
            item.period.start_date,
        )

    study_area_obs: list[HealthObservation] = []
    parent_region_obs: list[HealthObservation] = []
    country_obs: list[HealthObservation] = []
    parent_name = area.parent_administrative_region
    parent_fold = parent_name.casefold() if parent_name else None

    for item in observations:
        if item.geographic_unit.country_iso2 != area.iso_country_code:
            continue
        if observation_matches_study_area(item, study_area_id):
            study_area_obs.append(item)
        elif (
            parent_fold is not None
            and item.geographic_unit.geography_type == GeographyType.ADMINISTRATIVE
            and item.geographic_unit.source_geography_level == "REGION"
            and item.geographic_unit.name.casefold() == parent_fold
        ):
            parent_region_obs.append(item)
        elif item.geographic_unit.geography_type == GeographyType.COUNTRY:
            country_obs.append(item)

    study_area_obs.sort(key=_sort_key)
    parent_region_obs.sort(key=_sort_key)
    country_obs.sort(key=_sort_key)

    combined = study_area_obs + parent_region_obs + country_obs
    source_ids = {item.source_dataset_id for item in combined}
    if indicator_id is not None:
        indicator = get_indicator(indicator_id)
        if indicator is not None:
            source_ids.add(indicator.source_dataset_id)
    provenance = _source_provenance(source_ids)

    limitations = (
        "Study-area, parent-region, and country observations are strictly separated; "
        "regional and national values are context only and never represent local measurements.",
        "Absence of an observation for a period or geography is unavailable data, not zero.",
    )
    if not combined:
        return HealthBurdenContextResponse(
            status=ServiceAvailability.UNAVAILABLE,
            study_area_id=study_area_id,
            study_area_region=area.administrative_region,
            parent_region_name=parent_name,
            country_iso2=area.iso_country_code,
            source_provenance=provenance,
            limitations=limitations,
            reason="No persisted health-burden observations match this study area or its context.",
        )

    has_available = any(item.status == ObservationStatus.AVAILABLE for item in combined)
    response_status = (
        ServiceAvailability.AVAILABLE
        if has_available
        else ServiceAvailability.INSUFFICIENT_DATA
    )
    return HealthBurdenContextResponse(
        status=response_status,
        study_area_id=study_area_id,
        study_area_region=area.administrative_region,
        parent_region_name=parent_name,
        country_iso2=area.iso_country_code,
        study_area_observations=tuple(study_area_obs),
        parent_region_observations=tuple(parent_region_obs),
        country_observations=tuple(country_obs),
        source_provenance=provenance,
        limitations=limitations,
    )


def analyze_health_burden_trend(
    *,
    study_area_id: str | None = None,
    country_iso2: str | None = None,
    indicator_id: str = WHO_TB_INCIDENCE_INDICATOR_ID,
    geographic_code: str | None = None,
    geography_type: GeographyType | None = None,
    start_year: int | None = None,
    end_year: int | None = None,
) -> TemporalTrendResponse:
    """Compute a deterministic temporal trend only when observations are strictly comparable."""

    _validate_scope(study_area_id, country_iso2)
    indicator = get_indicator(indicator_id)
    if indicator is None:
        raise ValueError(f"unknown health indicator: {indicator_id}")

    result = get_health_burden_observations(
        study_area_id=study_area_id,
        country_iso2=country_iso2,
        indicator_id=indicator_id,
        geographic_code=geographic_code,
        geography_type=geography_type,
        start_year=start_year,
        end_year=end_year,
        limit=1000,
    )
    base_limitations = (
        *indicator.limitations,
        (
            "Trend comparisons require identical indicator, geography, unit, "
            "classification, and source vintage."
        ),
        "Missing or non-available periods are never interpolated.",
    )
    if result.status != ServiceAvailability.AVAILABLE:
        return TemporalTrendResponse(
            status=result.status,
            indicator_id=indicator.indicator_id,
            indicator_name=indicator.name,
            unit=indicator.unit,
            statistic_classification=indicator.statistic_classification,
            source_provenance=result.source_provenance,
            limitations=base_limitations,
            reason=result.reason,
        )

    observations = sorted(result.observations, key=lambda item: item.period.start_date)
    distinct_geographies = {obs.geographic_unit.geographic_unit_id for obs in observations}
    if len(distinct_geographies) != 1:
        return TemporalTrendResponse(
            status=ServiceAvailability.INSUFFICIENT_DATA,
            indicator_id=indicator.indicator_id,
            indicator_name=indicator.name,
            unit=indicator.unit,
            statistic_classification=indicator.statistic_classification,
            source_provenance=result.source_provenance,
            limitations=base_limitations,
            reason=(
                "Multiple geographic units match this query; specify geographic_code "
                "or geography_type to analyze one exact entity."
            ),
        )

    target_geo = observations[0].geographic_unit
    non_available = [obs for obs in observations if obs.status != ObservationStatus.AVAILABLE]
    if non_available:
        missing_labels = ", ".join(obs.period.label for obs in non_available)
        return TemporalTrendResponse(
            status=ServiceAvailability.INSUFFICIENT_DATA,
            indicator_id=indicator.indicator_id,
            indicator_name=indicator.name,
            unit=indicator.unit,
            statistic_classification=indicator.statistic_classification,
            geographic_unit=target_geo,
            source_provenance=result.source_provenance,
            limitations=base_limitations,
            reason=(
                f"Trend rejected because non-available period(s) exist ({missing_labels}); "
                "values are never interpolated."
            ),
        )

    if len(observations) < 2:
        return TemporalTrendResponse(
            status=ServiceAvailability.INSUFFICIENT_DATA,
            indicator_id=indicator.indicator_id,
            indicator_name=indicator.name,
            unit=indicator.unit,
            statistic_classification=indicator.statistic_classification,
            geographic_unit=target_geo,
            source_provenance=result.source_provenance,
            limitations=base_limitations,
            reason="At least two comparable periods are required to compute a temporal trend.",
        )

    # Check consecutive annual continuity when all periods are calendar_year.
    if all(obs.period.period_type == "calendar_year" for obs in observations):
        years = [obs.period.start_date.year for obs in observations]
        expected_years = list(range(years[0], years[-1] + 1))
        if years != expected_years:
            missing_years = sorted(set(expected_years) - set(years))
            return TemporalTrendResponse(
                status=ServiceAvailability.INSUFFICIENT_DATA,
                indicator_id=indicator.indicator_id,
                indicator_name=indicator.name,
                unit=indicator.unit,
                statistic_classification=indicator.statistic_classification,
                geographic_unit=target_geo,
                source_provenance=result.source_provenance,
                limitations=base_limitations,
                reason=(
                    "Missing calendar year(s) in range "
                    f"({', '.join(str(y) for y in missing_years)}); "
                    "missing periods are never interpolated."
                ),
            )

    for left, right in zip(observations, observations[1:], strict=False):
        if left.period.start_date >= right.period.start_date:
            return TemporalTrendResponse(
                status=ServiceAvailability.INSUFFICIENT_DATA,
                indicator_id=indicator.indicator_id,
                indicator_name=indicator.name,
                unit=indicator.unit,
                statistic_classification=indicator.statistic_classification,
                geographic_unit=target_geo,
                source_provenance=result.source_provenance,
                limitations=base_limitations,
                reason="Duplicate or overlapping reporting periods cannot form a temporal trend.",
            )
        comp = check_observations_comparable(left, right)
        if not comp.comparable:
            return TemporalTrendResponse(
                status=ServiceAvailability.INSUFFICIENT_DATA,
                indicator_id=indicator.indicator_id,
                indicator_name=indicator.name,
                unit=indicator.unit,
                statistic_classification=indicator.statistic_classification,
                geographic_unit=target_geo,
                source_provenance=result.source_provenance,
                limitations=base_limitations,
                reason=f"Observations are not comparable across periods: {comp.reason}",
            )

    points = tuple(
        TrendPoint(
            period_label=obs.period.label,
            start_date=obs.period.start_date,
            end_date=obs.period.end_date,
            value=float(obs.value) if obs.value is not None else 0.0,
            uncertainty=obs.uncertainty,
            source_vintage=obs.source_vintage,
        )
        for obs in observations
    )
    first_val = points[0].value
    last_val = points[-1].value
    abs_change = last_val - first_val
    pct_change = (abs_change / first_val) * 100.0 if first_val > 0 else None
    return TemporalTrendResponse(
        status=ServiceAvailability.AVAILABLE,
        indicator_id=indicator.indicator_id,
        indicator_name=indicator.name,
        unit=indicator.unit,
        statistic_classification=indicator.statistic_classification,
        geographic_unit=target_geo,
        points=points,
        start_period=points[0].period_label,
        end_period=points[-1].period_label,
        absolute_change=abs_change,
        percent_change=pct_change,
        source_provenance=result.source_provenance,
        limitations=base_limitations,
    )
