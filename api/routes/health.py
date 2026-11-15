from __future__ import annotations

from fastapi import APIRouter

from api.db import check_ready
from api.errors import ApiError
from api.schemas import HealthResponse

router = APIRouter()


@router.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    if not check_ready():
        raise ApiError(503, "STORAGE_UNAVAILABLE", "storage is not ready")
    return HealthResponse(status="ok", storage="ready")