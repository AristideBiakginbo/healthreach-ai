"""Typed API response models."""

from typing import Literal

from pydantic import BaseModel


class HealthResponse(BaseModel):
    """Liveness response; this does not assert external dependencies are ready."""

    status: Literal["ok"] = "ok"
    service: str
