"""Dependency injection container wiring adapters into application services."""

from functools import lru_cache

import redis.asyncio as redis
from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from starlette.requests import HTTPConnection

from app.adapters.cache.event_bus import InMemoryEventBus, RedisPubSubEventBus
from app.adapters.cache.probes import RedisProbe
from app.adapters.cache.redis_cache import RedisCacheStore
from app.adapters.cache.streams import RedisIngestionQueue
from app.adapters.db.graph_repository import PostgresGraphRepository
from app.adapters.db.probes import PostgresProbe
from app.adapters.db.repositories import PostgresChunkRepository, PostgresTitleRepository
from app.adapters.db.session import build_engine, build_session_factory
from app.adapters.db.similarity_repository import PostgresTitleSimilarityRepository
from app.adapters.db.trivia_repository import PostgresTriviaRepository
from app.adapters.db.watch_club_repository import PostgresWatchClubRepository
from app.adapters.embeddings.factory import build_embedding_provider
from app.adapters.ingest.registry import default_source_adapters
from app.adapters.llm.factory import build_llm_provider
from app.adapters.llm.graph_extractor import LLMGraphExtractor
from app.adapters.metadata.factory import build_metadata_catalog
from app.adapters.metadata.wikipedia import WikipediaPlotAdapter
from app.adapters.rerankers.factory import build_reranker_provider
from app.config import Settings, get_settings
from app.domain.ports import (
    CacheStore,
    ChunkRepository,
    EmbeddingProvider,
    EventBus,
    ExternalMediaCatalogProvider,
    GraphExtractor,
    GraphRepository,
    IngestionQueue,
    LLMProvider,
    MetricsRecorder,
    RerankerProvider,
    TitleRepository,
    TitleSimilarityRepository,
    TriviaRepository,
    WatchClubRepository,
)
from app.observability.metrics import get_prometheus_metrics
from app.services.catalog_import import CatalogImportService
from app.services.graph import GraphService
from app.services.health import ReadinessService
from app.services.ingestion import IngestionService
from app.services.plot_enrichment import PlotEnrichmentService
from app.services.qa import AnswerService
from app.services.recommendations import RecommendationService
from app.services.retrieval import RetrievalService
from app.services.trivia import TriviaService
from app.services.watch_club import WatchClubService


def get_readiness_service(settings: Settings = Depends(get_settings)) -> ReadinessService:
    """Build the ReadinessService with PostgreSQL and Redis probes."""
    probes = [
        PostgresProbe(database_url=settings.database_url),
        RedisProbe(redis_url=settings.redis_url),
    ]
    return ReadinessService(probes=probes)


def get_session_factory(
    conn: HTTPConnection,
    settings: Settings = Depends(get_settings),
) -> async_sessionmaker[AsyncSession]:
    """Return the shared async SQLAlchemy session factory."""
    factory = getattr(conn.app.state, "session_factory", None)
    if factory is None:
        engine = build_engine(settings.database_url)
        factory = build_session_factory(engine)
        conn.app.state.db_engine = engine
        conn.app.state.session_factory = factory
    return factory


def get_redis_client(
    conn: HTTPConnection,
    settings: Settings = Depends(get_settings),
) -> redis.Redis:
    """Return the shared async Redis client."""
    client = getattr(conn.app.state, "redis_client", None)
    if client is None:
        client = redis.from_url(settings.redis_url)
        conn.app.state.redis_client = client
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


@lru_cache(maxsize=1)
def _cached_reranker_provider(provider_name: str, model_name: str) -> RerankerProvider:
    settings = Settings(
        reranker_provider=provider_name,  # type: ignore[arg-type]
        reranker_model=model_name,
    )
    return build_reranker_provider(settings)


def get_reranker_provider(settings: Settings = Depends(get_settings)) -> RerankerProvider:
    """Provide the configured RerankerProvider."""
    return _cached_reranker_provider(settings.reranker_provider, settings.reranker_model)


def get_llm_provider(settings: Settings = Depends(get_settings)) -> LLMProvider:
    """Provide the configured LLMProvider."""
    return build_llm_provider(settings)


def get_cache_store(redis_client: redis.Redis = Depends(get_redis_client)) -> CacheStore:
    """Provide the Redis CacheStore adapter."""
    return RedisCacheStore(client=redis_client)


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


def get_metrics_recorder() -> MetricsRecorder:
    """Provide the process-wide Prometheus MetricsRecorder."""
    return get_prometheus_metrics()


def get_retrieval_service(
    chunk_repo: ChunkRepository = Depends(get_chunk_repository),
    embedder: EmbeddingProvider = Depends(get_embedding_provider),
    reranker: RerankerProvider = Depends(get_reranker_provider),
    settings: Settings = Depends(get_settings),
    metrics: MetricsRecorder = Depends(get_metrics_recorder),
) -> RetrievalService:
    """Assemble the hybrid RetrievalService."""
    return RetrievalService(
        chunk_repo=chunk_repo,
        embedder=embedder,
        reranker=reranker,
        min_dense_similarity=settings.min_dense_similarity,
        metrics=metrics,
    )


def get_answer_service(
    title_repo: TitleRepository = Depends(get_title_repository),
    retrieval: RetrievalService = Depends(get_retrieval_service),
    llm: LLMProvider = Depends(get_llm_provider),
    cache: CacheStore = Depends(get_cache_store),
    settings: Settings = Depends(get_settings),
    metrics: MetricsRecorder = Depends(get_metrics_recorder),
) -> AnswerService:
    """Assemble the spoiler-safe AnswerService."""
    return AnswerService(
        title_repo=title_repo,
        retrieval=retrieval,
        llm=llm,
        cache=cache,
        cache_ttl_seconds=settings.qa_cache_ttl_seconds,
        metrics=metrics,
    )


def get_graph_repository(
    session_factory: async_sessionmaker[AsyncSession] = Depends(get_session_factory),
) -> GraphRepository:
    """Provide the PostgreSQL GraphRepository adapter."""
    return PostgresGraphRepository(session_factory)


def get_graph_extractor(llm: LLMProvider = Depends(get_llm_provider)) -> GraphExtractor:
    """Provide the Pydantic-validated LLMGraphExtractor."""
    return LLMGraphExtractor(llm=llm)


def get_graph_service(
    title_repo: TitleRepository = Depends(get_title_repository),
    graph_repo: GraphRepository = Depends(get_graph_repository),
    extractor: GraphExtractor = Depends(get_graph_extractor),
) -> GraphService:
    """Assemble the progress-gated GraphService."""
    return GraphService(
        title_repo=title_repo,
        graph_repo=graph_repo,
        extractor=extractor,
    )


def get_watch_club_repository(
    session_factory: async_sessionmaker[AsyncSession] = Depends(get_session_factory),
) -> WatchClubRepository:
    """Provide the PostgreSQL WatchClubRepository adapter."""
    return PostgresWatchClubRepository(session_factory)


def get_event_bus(
    conn: HTTPConnection,
    settings: Settings = Depends(get_settings),
) -> EventBus:
    """Provide the configured EventBus (Redis Pub/Sub or in-memory fallback)."""
    bus = getattr(conn.app.state, "event_bus", None)
    if bus is not None:
        return bus
    if settings.app_env == "test":
        bus = InMemoryEventBus()
    else:
        bus = RedisPubSubEventBus(client=get_redis_client(conn, settings))
    conn.app.state.event_bus = bus
    return bus


def get_watch_club_service(
    title_repo: TitleRepository = Depends(get_title_repository),
    room_repo: WatchClubRepository = Depends(get_watch_club_repository),
    event_bus: EventBus = Depends(get_event_bus),
    metrics: MetricsRecorder = Depends(get_metrics_recorder),
) -> WatchClubService:
    """Assemble the spoiler-safe WatchClubService."""
    return WatchClubService(
        title_repo=title_repo,
        room_repo=room_repo,
        event_bus=event_bus,
        metrics=metrics,
    )


def get_trivia_repository(
    session_factory: async_sessionmaker[AsyncSession] = Depends(get_session_factory),
) -> TriviaRepository:
    """Provide the PostgreSQL TriviaRepository adapter."""
    return PostgresTriviaRepository(session_factory)


def get_trivia_service(
    title_repo: TitleRepository = Depends(get_title_repository),
    trivia_repo: TriviaRepository = Depends(get_trivia_repository),
) -> TriviaService:
    """Assemble the progress-gated TriviaService."""
    return TriviaService(title_repo=title_repo, trivia_repo=trivia_repo)


def get_title_similarity_repository(
    session_factory: async_sessionmaker[AsyncSession] = Depends(get_session_factory),
) -> TitleSimilarityRepository:
    """Provide the PostgreSQL pgvector TitleSimilarityRepository."""
    return PostgresTitleSimilarityRepository(session_factory)


def get_metadata_catalog(
    settings: Settings = Depends(get_settings),
) -> ExternalMediaCatalogProvider:
    """Provide the configured ExternalMediaCatalogProvider (Mock or TMDB)."""
    return build_metadata_catalog(settings)


def get_recommendation_service(
    title_repo: TitleRepository = Depends(get_title_repository),
    similarity_repo: TitleSimilarityRepository = Depends(get_title_similarity_repository),
    embedder: EmbeddingProvider = Depends(get_embedding_provider),
    external_catalog: ExternalMediaCatalogProvider = Depends(get_metadata_catalog),
) -> RecommendationService:
    """Assemble the RecommendationService for pgvector + TMDB recommendations."""
    return RecommendationService(
        title_repo=title_repo,
        similarity_repo=similarity_repo,
        embedder=embedder,
        external_catalog=external_catalog,
    )


def get_catalog_import_service(
    title_repo: TitleRepository = Depends(get_title_repository),
    ingestion_service: IngestionService = Depends(get_ingestion_service),
    graph_service: GraphService = Depends(get_graph_service),
    similarity_repo: TitleSimilarityRepository = Depends(get_title_similarity_repository),
    embedder: EmbeddingProvider = Depends(get_embedding_provider),
    external_catalog: ExternalMediaCatalogProvider = Depends(get_metadata_catalog),
) -> CatalogImportService:
    """Assemble the CatalogImportService for one-click TMDB/curated imports."""
    return CatalogImportService(
        title_repo=title_repo,
        ingestion_service=ingestion_service,
        graph_service=graph_service,
        similarity_repo=similarity_repo,
        embedder=embedder,
        external_catalog=external_catalog,
    )


def get_plot_enrichment_service(
    settings: Settings = Depends(get_settings),
    title_repo: TitleRepository = Depends(get_title_repository),
    ingestion_service: IngestionService = Depends(get_ingestion_service),
    graph_service: GraphService = Depends(get_graph_service),
) -> PlotEnrichmentService:
    """Assemble PlotEnrichmentService with Wikipedia plot fetch and configured LLM flag."""
    return PlotEnrichmentService(
        title_repo=title_repo,
        ingestion_service=ingestion_service,
        graph_service=graph_service,
        plot_fetcher=WikipediaPlotAdapter(),
        llm_enabled=settings.llm_provider != "mock",
        llm_provider_name=settings.llm_provider,
    )
