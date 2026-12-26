"""Read-only API for modeled access-priority screening."""

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse

from app.auth.dependencies import require_principal, require_study_area
from app.auth.models import Principal
from app.equity.service import (
    get_equity_results,
    get_equity_sensitivity,
    get_equity_status,
    get_equity_summary,
)

REQUIRE_PRINCIPAL = Depends(require_principal)

router = APIRouter(prefix="/api/equity", tags=["equity"])


def _http_status(payload: dict[str, object]) -> dict[str, object] | JSONResponse:
    if payload.get("status") == "invalid_input":
        return JSONResponse(status_code=422, content=payload)
    return payload


@router.get("/status", response_model=None)
def equity_status(
    study_area_id: str = Query(default=""),
    principal: Principal = REQUIRE_PRINCIPAL,
) -> dict[str, object] | JSONResponse:
    """Report source-data and persisted-result readiness."""

    if study_area_id:
        require_study_area(principal, study_area_id)
    return _http_status(get_equity_status(study_area_id))


@router.get("/summary", response_model=None)
def equity_summary(
    study_area_id: str = Query(default=""),
    principal: Principal = REQUIRE_PRINCIPAL,
) -> dict[str, object] | JSONResponse:
    """Return the six threshold summaries and interpretation notes."""

    if study_area_id:
        require_study_area(principal, study_area_id)
    return _http_status(get_equity_summary(study_area_id))


@router.get("/results", response_model=None)
def equity_results(
    study_area_id: str = Query(default=""),
    threshold_minutes: str = Query(default="30"),
    offset: str = Query(default="0"),
    limit: str = Query(default="200"),
    principal: Principal = REQUIRE_PRINCIPAL,
) -> dict[str, object] | JSONResponse:
    """Return paginated cell-level GeoJSON screening results."""

    if study_area_id:
        require_study_area(principal, study_area_id)
    try:
        parsed_threshold = int(threshold_minutes)
        parsed_offset = int(offset)
        parsed_limit = int(limit)
    except ValueError:
        return JSONResponse(
            status_code=422,
            content={
                "status": "invalid_input",
                "study_area_id": study_area_id,
                "reason": "threshold_minutes, offset, and limit must be integers.",
            },
        )
    payload = get_equity_results(
        study_area_id,
        parsed_threshold,
        parsed_offset,
        parsed_limit,
    )
    return _http_status(payload)


@router.get("/sensitivity", response_model=None)
def equity_sensitivity(
    study_area_id: str = Query(default=""),
    principal: Principal = REQUIRE_PRINCIPAL,
) -> dict[str, object] | JSONResponse:
    """Compare coverage across configured thresholds without area rankings."""

    if study_area_id:
        require_study_area(principal, study_area_id)
    return _http_status(get_equity_sensitivity(study_area_id))
