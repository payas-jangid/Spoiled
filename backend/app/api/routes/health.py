"""Liveness and readiness endpoints."""

from fastapi import APIRouter, Depends, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app.config import Settings, get_settings
from app.container import get_readiness_service
from app.services.health import ReadinessService

router = APIRouter(tags=["health"])


class HealthResponse(BaseModel):
    """Response payload for liveness checks."""

    status: str
    service: str
    env: str


class DependencyStatus(BaseModel):
    """Health details for a single external dependency."""

    name: str
    healthy: bool
    detail: str | None = None


class ReadinessResponse(BaseModel):
    """Response payload for dependency readiness checks."""

    status: str
    checks: list[DependencyStatus]


@router.get("/health", response_model=HealthResponse, status_code=status.HTTP_200_OK)
async def liveness(settings: Settings = Depends(get_settings)) -> HealthResponse:
    """Confirm the API process is alive."""
    return HealthResponse(
        status="ok",
        service=settings.app_name,
        env=settings.app_env,
    )


@router.get(
    "/ready",
    response_model=ReadinessResponse,
    responses={status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ReadinessResponse}},
)
async def readiness(
    service: ReadinessService = Depends(get_readiness_service),
) -> JSONResponse:
    """Probe backing infrastructure dependencies (Postgres and Redis)."""
    report = await service.evaluate()
    payload = ReadinessResponse(
        status="ready" if report.ready else "degraded",
        checks=[
            DependencyStatus(name=item.name, healthy=item.healthy, detail=item.detail)
            for item in report.checks
        ],
    )
    http_status = status.HTTP_200_OK if report.ready else status.HTTP_503_SERVICE_UNAVAILABLE
    return JSONResponse(status_code=http_status, content=payload.model_dump())
