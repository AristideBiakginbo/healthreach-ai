"""Read-only API for catalogued and explicitly ingested health-burden data."""

import re
from typing import NoReturn

from fastapi import APIRouter, Depends, HTTPException, Query

from app.auth.dependencies import require_principal, require_study_area
from app.auth.models import Principal
from app.health_burden.catalog import WHO_TB_INCIDENCE_INDICATOR_ID
from app.health_burden.schemas import (
    GeographyType,
    HealthBurdenContextResponse,
    HealthBurdenStatusResponse,
    HealthDataGapReport,
    IndicatorListResponse,
    ObservationQueryResponse,
    ObservationSummaryResponse,
    TemporalTrendResponse,
)
from app.health_burden.service import (
    analyze_health_burden_trend,
    get_health_burden_context,
    get_health_burden_observations,
    get_health_burden_status,
    list_available_health_indicators,
    report_health_data_gaps,
    summarize_health_burden_observation,
)

REQUIRE_PRINCIPAL = Depends(require_principal)

router = APIRouter(prefix="/api/health-burden", tags=["health-burden"])
STUDY_AREA_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,119}$")


def _raise_service_error(error: ValueError) -> NoReturn:
    message = str(error)
    if message.startswith("unknown study area:"):
        raise HTTPException(
            status_code=404,
            detail={"code": "study_area_not_found", "message": "Study area was not found."},
        ) from error
    if message.startswith("unknown health indicator:"):
        raise HTTPException(
            status_code=404,
            detail={"code": "indicator_not_found", "message": "Indicator was not found."},
        ) from error
    raise HTTPException(
        status_code=422,
        detail={"code": "invalid_query", "message": message},
    ) from error


def _validate_scope(
    study_area_id: str | None,
    country_iso2: str | None,
    principal: Principal,
) -> None:
    if (study_area_id is None) == (country_iso2 is None):
        raise HTTPException(
            status_code=422,
            detail={
                "code": "invalid_scope",
                "message": "Provide exactly one of study_area_id or country_iso2.",
            },
        )
    if study_area_id is not None and not STUDY_AREA_PATTERN.fullmatch(study_area_id):
        raise HTTPException(
            status_code=422,
            detail={"code": "invalid_study_area", "message": "study_area_id is invalid."},
        )
    if study_area_id is not None:
        require_study_area(principal, study_area_id)
    if study_area_id is not None:
        require_study_area(principal, study_area_id)


@router.get("/indicators", response_model=IndicatorListResponse)
def get_indicators(
    study_area_id: str | None = Query(default=None, max_length=120),
    country_iso2: str | None = Query(default=None, pattern=r"^[A-Za-z]{2}$"),
    principal: Principal = REQUIRE_PRINCIPAL,
) -> IndicatorListResponse:
    """List catalog definitions and persisted availability; never fetches a source."""

    if study_area_id is not None and country_iso2 is not None:
        raise HTTPException(
            status_code=422,
            detail={"code": "invalid_scope", "message": "Specify only one scope."},
        )
    if study_area_id is not None and not STUDY_AREA_PATTERN.fullmatch(study_area_id):
        raise HTTPException(
            status_code=422,
            detail={"code": "invalid_study_area", "message": "study_area_id is invalid."},
        )
    try:
        return list_available_health_indicators(
            study_area_id=study_area_id,
            country_iso2=country_iso2,
        )
    except ValueError as error:
        _raise_service_error(error)


@router.get("/observations", response_model=ObservationQueryResponse)
def get_observations(
    study_area_id: str | None = Query(default=None, max_length=120),
    country_iso2: str | None = Query(default=None, pattern=r"^[A-Za-z]{2}$"),
    indicator_id: str | None = Query(default=None, max_length=200),
    condition_id: str | None = Query(default=None, max_length=160),
    geographic_code: str | None = Query(default=None, max_length=160),
    geography_type: GeographyType | None = None,
    start_year: int | None = Query(default=None, ge=1900, le=2200),
    end_year: int | None = Query(default=None, ge=1900, le=2200),
    source_vintage: str | None = Query(default=None, max_length=160),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=200, ge=1, le=1000),
    principal: Principal = REQUIRE_PRINCIPAL,
) -> ObservationQueryResponse:
    """Read observations from persisted snapshots only."""

    _validate_scope(study_area_id, country_iso2, principal)
    try:
        return get_health_burden_observations(
            study_area_id=study_area_id,
            country_iso2=country_iso2,
            indicator_id=indicator_id,
            condition_id=condition_id,
            geographic_code=geographic_code,
            geography_type=geography_type,
            start_year=start_year,
            end_year=end_year,
            source_vintage=source_vintage,
            offset=offset,
            limit=limit,
        )
    except ValueError as error:
        _raise_service_error(error)


@router.get("/summary", response_model=ObservationSummaryResponse)
def get_summary(
    study_area_id: str | None = Query(default=None, max_length=120),
    country_iso2: str | None = Query(default=None, pattern=r"^[A-Za-z]{2}$"),
    indicator_id: str = Query(
        default=WHO_TB_INCIDENCE_INDICATOR_ID,
        max_length=200,
    ),
    geographic_code: str | None = Query(default=None, max_length=160),
    geography_type: GeographyType | None = None,
    year: int = Query(..., ge=1900, le=2200),
    principal: Principal = REQUIRE_PRINCIPAL,
) -> ObservationSummaryResponse:
    """Return one exact observation; multiple years are not averaged."""

    _validate_scope(study_area_id, country_iso2, principal)
    try:
        return summarize_health_burden_observation(
            study_area_id=study_area_id,
            country_iso2=country_iso2,
            indicator_id=indicator_id,
            geographic_code=geographic_code,
            geography_type=geography_type,
            year=year,
        )
    except ValueError as error:
        _raise_service_error(error)


@router.get("/status", response_model=HealthBurdenStatusResponse)
def get_status(
    study_area_id: str | None = Query(default=None, max_length=120),
    country_iso2: str | None = Query(default=None, pattern=r"^[A-Za-z]{2}$"),
    indicator_id: str = Query(
        default=WHO_TB_INCIDENCE_INDICATOR_ID,
        max_length=200,
    ),
    principal: Principal = REQUIRE_PRINCIPAL,
) -> HealthBurdenStatusResponse:
    """Report source-backed availability for one exact area or country scope."""

    _validate_scope(study_area_id, country_iso2, principal)
    try:
        return get_health_burden_status(
            study_area_id=study_area_id,
            country_iso2=country_iso2,
            indicator_id=indicator_id,
        )
    except ValueError as error:
        _raise_service_error(error)


@router.get("/trends", response_model=TemporalTrendResponse)
def get_trends(
    study_area_id: str | None = Query(default=None, max_length=120),
    country_iso2: str | None = Query(default=None, pattern=r"^[A-Za-z]{2}$"),
    indicator_id: str = Query(
        default=WHO_TB_INCIDENCE_INDICATOR_ID,
        max_length=200,
    ),
    geographic_code: str | None = Query(default=None, max_length=160),
    geography_type: GeographyType | None = None,
    start_year: int | None = Query(default=None, ge=1900, le=2200),
    end_year: int | None = Query(default=None, ge=1900, le=2200),
    principal: Principal = REQUIRE_PRINCIPAL,
) -> TemporalTrendResponse:
    """Compute a validated temporal trend from persisted snapshots only."""

    _validate_scope(study_area_id, country_iso2, principal)
    try:
        return analyze_health_burden_trend(
            study_area_id=study_area_id,
            country_iso2=country_iso2,
            indicator_id=indicator_id,
            geographic_code=geographic_code,
            geography_type=geography_type,
            start_year=start_year,
            end_year=end_year,
        )
    except ValueError as error:
        _raise_service_error(error)


@router.get("/gaps", response_model=HealthDataGapReport)
def get_data_gaps(
    study_area_id: str | None = Query(default=None, max_length=120),
    country_iso2: str | None = Query(default=None, pattern=r"^[A-Za-z]{2}$"),
    indicator_id: str = Query(
        default=WHO_TB_INCIDENCE_INDICATOR_ID,
        max_length=200,
    ),
    geographic_code: str | None = Query(default=None, max_length=160),
    geography_type: GeographyType | None = None,
    start_year: int = Query(..., ge=1900, le=2200),
    end_year: int = Query(..., ge=1900, le=2200),
    principal: Principal = REQUIRE_PRINCIPAL,
) -> HealthDataGapReport:
    """Report source gaps without imputing values."""

    _validate_scope(study_area_id, country_iso2, principal)
    try:
        return report_health_data_gaps(
            study_area_id=study_area_id,
            country_iso2=country_iso2,
            indicator_id=indicator_id,
            geographic_code=geographic_code,
            geography_type=geography_type,
            start_year=start_year,
            end_year=end_year,
        )
    except ValueError as error:
        _raise_service_error(error)


@router.get("/context", response_model=HealthBurdenContextResponse)
def get_context(
    study_area_id: str = Query(..., min_length=1, max_length=120),
    indicator_id: str | None = Query(default=None, max_length=200),
    condition_id: str | None = Query(default=None, max_length=160),
    start_year: int | None = Query(default=None, ge=1900, le=2200),
    end_year: int | None = Query(default=None, ge=1900, le=2200),
    principal: Principal = REQUIRE_PRINCIPAL,
) -> HealthBurdenContextResponse:
    """Return study-area, parent-region, and country observations strictly separated."""

    if not STUDY_AREA_PATTERN.fullmatch(study_area_id):
        raise HTTPException(
            status_code=422,
            detail={"code": "invalid_study_area", "message": "study_area_id is invalid."},
        )
    require_study_area(principal, study_area_id)
    try:
        return get_health_burden_context(
            study_area_id=study_area_id,
            indicator_id=indicator_id,
            condition_id=condition_id,
            start_year=start_year,
            end_year=end_year,
        )
    except ValueError as error:
        _raise_service_error(error)
