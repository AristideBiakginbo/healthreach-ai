"""Application liveness endpoint."""

from fastapi import APIRouter

from app.api.schemas import HealthResponse
from app.config import get_settings

router = APIRouter(prefix="/api", tags=["health"])


@router.get("/health", response_model=HealthResponse)
def read_health() -> HealthResponse:
    """Report that the application process can serve requests."""
    return HealthResponse(service=get_settings().app_name)
