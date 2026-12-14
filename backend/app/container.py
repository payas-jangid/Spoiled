"""Dependency injection container wiring adapters into application services."""

from fastapi import Depends

from app.adapters.cache.probes import RedisProbe
from app.adapters.db.probes import PostgresProbe
from app.config import Settings, get_settings
from app.services.health import ReadinessService


def get_readiness_service(settings: Settings = Depends(get_settings)) -> ReadinessService:
    """Build the ReadinessService with PostgreSQL and Redis probes."""
    probes = [
        PostgresProbe(database_url=settings.database_url),
        RedisProbe(redis_url=settings.redis_url),
    ]
    return ReadinessService(probes=probes)
