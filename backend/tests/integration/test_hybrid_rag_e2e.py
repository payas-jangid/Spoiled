"""End-to-end integration tests for hybrid RAG, Redis caching, and zero-spoiler gating."""

from uuid import uuid4

import redis.asyncio as redis
from sqlalchemy import delete

from app.adapters.cache.redis_cache import RedisCacheStore
from app.adapters.db.models import MediaTitleORM
from app.adapters.db.repositories import PostgresChunkRepository, PostgresTitleRepository
from app.adapters.db.session import build_engine, build_session_factory
from app.adapters.embeddings.mock import DeterministicFeatureHashEmbedder
from app.adapters.ingest.registry import default_source_adapters
from app.adapters.llm.mock import MockGroundedLLM
from app.adapters.rerankers.noop import PassThroughReranker
from app.config import get_settings
from app.domain.models import IngestionJob, MediaType, ProgressCursor
from app.services.ingestion import IngestionService
from app.services.qa import AnswerService, build_qa_cache_key
from app.services.retrieval import RetrievalService


async def test_end_to_end_hybrid_rag_cache_and_zero_spoiler_boundary() -> None:
    settings = get_settings()
    engine = build_engine(settings.database_url)
    session_factory = build_session_factory(engine)
    redis_client = redis.from_url(settings.redis_url)

    run_id = uuid4().hex[:8]
    slug = f"e2e-rag-{run_id}"
    title_id = None
    created_cache_keys: list[str] = []

    try:
        title_repo = PostgresTitleRepository(session_factory)
        chunk_repo = PostgresChunkRepository(session_factory)
        embedder = DeterministicFeatureHashEmbedder(dimension=384)
        ingestion = IngestionService(
            title_repo=title_repo,
            chunk_repo=chunk_repo,
            embedder=embedder,
            source_adapters=default_source_adapters(),
        )

        units = [
            (
                ProgressCursor.from_episode(1, 1),
                "srt",
                "1\n00:01:00,000 --> 00:01:04,000\n"
                "Watchmaker Julian repairs brass clocks in Signal Bay.",
            ),
            (
                ProgressCursor.from_episode(1, 3),
                "markdown",
                "# Pier\nDr. Aris Thorne says the lighthouse doors were welded shut.",
            ),
            (
                ProgressCursor.from_episode(2, 1),
                "markdown",
                "# Cipher Reveal\n"
                "Julian is secretly Elena's brother Mateo, and Aris sabotaged the reactor.",
            ),
        ]
        for cursor, source_type, content in units:
            await ingestion.ingest(
                IngestionJob(
                    title_slug=slug,
                    title_name="E2E Mystery",
                    media_type=MediaType.TV_SHOW,
                    unit_order=cursor.unit_order,
                    unit_label=cursor.label,
                    source_type=source_type,
                    raw_content=content,
                )
            )

        title = await title_repo.get_title_by_slug(slug)
        assert title is not None
        title_id = title.id

        retrieval = RetrievalService(
            chunk_repo=chunk_repo,
            embedder=embedder,
            reranker=PassThroughReranker(),
            min_dense_similarity=settings.min_dense_similarity,
        )
        qa = AnswerService(
            title_repo=title_repo,
            retrieval=retrieval,
            llm=MockGroundedLLM(),
            cache=RedisCacheStore(redis_client),
            cache_ttl_seconds=60,
        )

        s1_cursor = ProgressCursor.from_episode(1, 3)
        s2_cursor = ProgressCursor.from_episode(2, 1)

        # 1. Early question on Julian returns S01E01 watchmaker facts and hides Mateo.
        q_julian = "Who is Julian?"
        created_cache_keys.append(build_qa_cache_key(title.id, s1_cursor.unit_order, q_julian))
        first = await qa.ask(slug, q_julian, s1_cursor)
        assert first.abstained is False
        assert first.cached is False
        assert "watchmaker" in first.answer.lower()
        assert "mateo" not in first.answer.lower()
        assert all(c.unit_order <= s1_cursor.unit_order for c in first.citations)

        # 2. Repeat query hits real Redis cache.
        second = await qa.ask(slug, q_julian, s1_cursor)
        assert second.cached is True
        assert second.answer == first.answer

        # 3. Query purely about S02E01 twist at S01E03 must abstain and never leak reactor sabotage.
        q_sabotage = "Who sabotaged the reactor?"
        created_cache_keys.append(build_qa_cache_key(title.id, s1_cursor.unit_order, q_sabotage))
        early_sabotage = await qa.ask(slug, q_sabotage, s1_cursor)
        assert early_sabotage.abstained is True
        assert early_sabotage.citations == ()
        assert "sabotaged" not in early_sabotage.answer.lower()

        # 4. Same sabotage question at S02E01 unlocks the answer cleanly.
        created_cache_keys.append(build_qa_cache_key(title.id, s2_cursor.unit_order, q_sabotage))
        unlocked_sabotage = await qa.ask(slug, q_sabotage, s2_cursor)
        assert unlocked_sabotage.abstained is False
        assert unlocked_sabotage.cached is False
        assert "sabotaged" in unlocked_sabotage.answer.lower()
        assert any(c.unit_label == "S02E01" for c in unlocked_sabotage.citations)
    finally:
        if created_cache_keys:
            await redis_client.delete(*created_cache_keys)
        await redis_client.aclose()
        if title_id is not None:
            async with session_factory() as session:
                await session.execute(delete(MediaTitleORM).where(MediaTitleORM.id == title_id))
                await session.commit()
        await engine.dispose()
