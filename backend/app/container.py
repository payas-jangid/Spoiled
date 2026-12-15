"""Dependency injection container wiring adapters into application services."""

from functools import lru_cache

import redis.asyncio as redis
from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.adapters.cache.probes import RedisProbe
from app.adapters.cache.streams import RedisIngestionQueue
from app.adapters.db.probes import PostgresProbe
from app.adapters.db.repositories import PostgresChunkRepository, PostgresTitleRepository
from app.adapters.db.session import build_engine, build_session_factory
from app.adapters.embeddings.factory import build_embedding_provider
from app.adapters.ingest.registry import default_source_adapters
from app.config import Settings, get_settings
from app.domain.ports import ChunkRepository, EmbeddingProvider, IngestionQueue, TitleRepository
from app.services.health import ReadinessService
from app.services.ingestion import IngestionService


def get_readiness_service(settings: Settings = Depends(get_settings)) -> ReadinessService:
    """Build the ReadinessService with PostgreSQL and Redis probes."""
    probes = [
        PostgresProbe(database_url=settings.database_url),
        RedisProbe(redis_url=settings.redis_url),
    ]
    return ReadinessService(probes=probes)


def get_session_factory(
    request: Request,
    settings: Settings = Depends(get_settings),
) -> async_sessionmaker[AsyncSession]:
    """Return the shared async SQLAlchemy session factory."""
    factory = getattr(request.app.state, "session_factory", None)
    if factory is None:
        engine = build_engine(settings.database_url)
        factory = build_session_factory(engine)
        request.app.state.db_engine = engine
        request.app.state.session_factory = factory
    return factory


def get_redis_client(
    request: Request,
    settings: Settings = Depends(get_settings),
) -> redis.Redis:
    """Return the shared async Redis client."""
    client = getattr(request.app.state, "redis_client", None)
    if client is None:
        client = redis.from_url(settings.redis_url)
        request.app.state.redis_client = client
    return client


def get_title_repository(
    session_factory: async_sessionmaker[AsyncSession] = Depends(get_session_factory),
) -> TitleRepository:
    """Provide the PostgreSQL TitleRepository adapter."""
    return PostgresTitleRepository(session_factory)


def get_chunk_repository(
    session_factory: async_sessionmaker[AsyncSession] = Depends(get_session_factory),
) -> ChunkRepository:
    """Provide the PostgreSQL ChunkRepository adapter."""
    return PostgresChunkRepository(session_factory)


@lru_cache(maxsize=1)
def _cached_embedding_provider(
    provider_name: str,
    dimension: int,
    model: str,
    api_url: str,
    api_key: str | None,
    local_model: str,
) -> EmbeddingProvider:
    settings = Settings(
        embedding_provider=provider_name,  # type: ignore[arg-type]
        embedding_dimension=dimension,
        embedding_model=model,
        embedding_api_url=api_url,
        embedding_api_key=api_key,
        local_embedding_model=local_model,
    )
    return build_embedding_provider(settings)


def get_embedding_provider(settings: Settings = Depends(get_settings)) -> EmbeddingProvider:
    """Provide the configured EmbeddingProvider (cached across requests)."""
    return _cached_embedding_provider(
        settings.embedding_provider,
        settings.embedding_dimension,
        settings.embedding_model,
        settings.embedding_api_url,
        settings.embedding_api_key,
        settings.local_embedding_model,
    )


def get_ingestion_service(
    title_repo: TitleRepository = Depends(get_title_repository),
    chunk_repo: ChunkRepository = Depends(get_chunk_repository),
    embedder: EmbeddingProvider = Depends(get_embedding_provider),
) -> IngestionService:
    """Assemble the IngestionService with configured repositories and embedder."""
    return IngestionService(
        title_repo=title_repo,
        chunk_repo=chunk_repo,
        embedder=embedder,
        source_adapters=default_source_adapters(),
    )


def get_ingestion_queue(
    redis_client: redis.Redis = Depends(get_redis_client),
) -> IngestionQueue:
    """Provide the Redis Streams IngestionQueue adapter."""
    return RedisIngestionQueue(client=redis_client)
