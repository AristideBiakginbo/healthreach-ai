"""Read-only / scenario-parameterized API for Health Priority Intelligence."""

from fastapi import APIRouter, Depends, HTTPException, Query

from app.auth.dependencies import require_principal, require_study_area
from app.auth.models import Principal
from app.priority.engine import analyze_priority_sensitivity, compute_health_priority
from app.priority.schemas import (
    HealthPriorityRequest,
    HealthPriorityResult,
    PrioritySensitivityResult,
    PriorityWeights,
)

REQUIRE_PRINCIPAL = Depends(require_principal)

router = APIRouter(prefix="/api/priority", tags=["priority"])


@router.get("/assess", response_model=HealthPriorityResult)
def assess_priority_get(
    study_area_id: str = Query(..., min_length=1, max_length=120),
    threshold_minutes: int = Query(default=30, gt=0, le=360),
    burden_indicator_id: str | None = Query(default=None, max_length=200),
    allow_partial: bool = Query(default=True),
    principal: Principal = REQUIRE_PRINCIPAL,
) -> HealthPriorityResult:
    """Compute an explainable Health Priority assessment from persisted inputs."""

    require_study_area(principal, study_area_id)
    try:
        request = HealthPriorityRequest(
            study_area_id=study_area_id,
            threshold_minutes=threshold_minutes,
            burden_indicator_id=burden_indicator_id,
            allow_partial=allow_partial,
            weights=PriorityWeights(),
        )
        return compute_health_priority(request)
    except ValueError as error:
        message = str(error)
        if message.startswith("unknown study area:"):
            raise HTTPException(
                status_code=404,
                detail={"code": "study_area_not_found", "message": "Study area was not found."},
            ) from error
        raise HTTPException(
            status_code=422,
            detail={"code": "invalid_priority_request", "message": message},
        ) from error


@router.post("/assess", response_model=HealthPriorityResult)
def assess_priority_post(
    request: HealthPriorityRequest,
    principal: Principal = REQUIRE_PRINCIPAL,
) -> HealthPriorityResult:
    """Compute an explainable Health Priority assessment with custom weights."""

    require_study_area(principal, request.study_area_id)
    try:
        return compute_health_priority(request)
    except ValueError as error:
        message = str(error)
        if message.startswith("unknown study area:"):
            raise HTTPException(
                status_code=404,
                detail={"code": "study_area_not_found", "message": "Study area was not found."},
            ) from error
        raise HTTPException(
            status_code=422,
            detail={"code": "invalid_priority_request", "message": message},
        ) from error


@router.get("/sensitivity", response_model=PrioritySensitivityResult)
def analyze_priority_sensitivity_get(
    study_area_id: str = Query(..., min_length=1, max_length=120),
    threshold_minutes: int = Query(default=30, gt=0, le=360),
    burden_indicator_id: str | None = Query(default=None, max_length=200),
    allow_partial: bool = Query(default=True),
    principal: Principal = REQUIRE_PRINCIPAL,
) -> PrioritySensitivityResult:
    """Compare reproducible preset priority weighting scenarios."""

    require_study_area(principal, study_area_id)
    try:
        request = HealthPriorityRequest(
            study_area_id=study_area_id,
            threshold_minutes=threshold_minutes,
            burden_indicator_id=burden_indicator_id,
            allow_partial=allow_partial,
            weights=PriorityWeights(),
        )
        return analyze_priority_sensitivity(request)
    except ValueError as error:
        message = str(error)
        if message.startswith("unknown study area:"):
            raise HTTPException(
                status_code=404,
                detail={"code": "study_area_not_found", "message": "Study area was not found."},
            ) from error
        raise HTTPException(
            status_code=422,
            detail={"code": "invalid_priority_request", "message": message},
        ) from error
