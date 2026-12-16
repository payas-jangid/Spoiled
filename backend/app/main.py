"""FastAPI application entrypoint and resource lifespan management."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import redis.asyncio as redis
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.adapters.db.session import build_engine, build_session_factory
from app.api.routes.graph import router as graph_router
from app.api.routes.health import router as health_router
from app.api.routes.metrics import router as metrics_router
from app.api.routes.qa import router as qa_router
from app.api.routes.recommendations import router as recommendations_router
from app.api.routes.titles import router as titles_router
from app.api.routes.trivia import router as trivia_router
from app.api.routes.watch_club import router as watch_club_router
from app.config import get_settings
from app.observability.logging import configure_json_logging
from app.observability.metrics import get_prometheus_metrics
from app.observability.middleware import ObservabilityMiddleware


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Initialize shared PostgreSQL and Redis pools and dispose them cleanly."""
    settings = get_settings()
    engine = build_engine(settings.database_url)
    app.state.db_engine = engine
    app.state.session_factory = build_session_factory(engine)
    app.state.redis_client = redis.from_url(settings.redis_url)
    try:
        yield
    finally:
        redis_client = getattr(app.state, "redis_client", None)
        if redis_client is not None:
            await redis_client.aclose()
        db_engine = getattr(app.state, "db_engine", None)
        if db_engine is not None:
            await db_engine.dispose()


def create_app() -> FastAPI:
    """Create and configure the Spoiled FastAPI application."""
    settings = get_settings()
    if settings.app_env != "test":
        configure_json_logging()
    app = FastAPI(
        title=settings.app_name,
        debug=settings.app_debug,
        version="0.1.0",
        lifespan=lifespan,
    )
    app.add_middleware(ObservabilityMiddleware, metrics=get_prometheus_metrics())
    origins = [origin.strip() for origin in settings.cors_origins.split(",") if origin.strip()]
    if origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=origins,
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )
    app.include_router(health_router)
    app.include_router(metrics_router)
    app.include_router(titles_router, prefix=settings.api_v1_prefix)
    app.include_router(qa_router, prefix=settings.api_v1_prefix)
    app.include_router(graph_router, prefix=settings.api_v1_prefix)
    app.include_router(watch_club_router, prefix=settings.api_v1_prefix)
    app.include_router(trivia_router, prefix=settings.api_v1_prefix)
    app.include_router(recommendations_router, prefix=settings.api_v1_prefix)
    return app


app = create_app()
