"""Integration tests for Redis Streams worker ingestion and Postgres deduplication."""

from uuid import uuid4

import redis.asyncio as redis
from sqlalchemy import delete

from app.adapters.cache.streams import RedisIngestionQueue
from app.adapters.db.models import MediaTitleORM
from app.adapters.db.repositories import PostgresChunkRepository, PostgresTitleRepository
from app.adapters.db.session import build_engine, build_session_factory
from app.adapters.embeddings.mock import DeterministicFeatureHashEmbedder
from app.adapters.ingest.registry import default_source_adapters
from app.config import get_settings
from app.domain.models import IngestionJob, MediaType, ProgressCursor
from app.services.ingestion import IngestionService
from app.workers.ingestion_worker import IngestionWorker


async def test_redis_stream_worker_ingests_deduplicates_and_respects_spoilers() -> None:
    settings = get_settings()
    engine = build_engine(settings.database_url)
    session_factory = build_session_factory(engine)
    redis_client = redis.from_url(settings.redis_url)

    run_id = uuid4().hex[:8]
    stream_key = f"spoiled:test:ingest:{run_id}"
    dlq_key = f"spoiled:test:ingest:{run_id}:dlq"
    slug = f"stream-series-{run_id}"
    title_id = None

    try:
        title_repo = PostgresTitleRepository(session_factory)
        chunk_repo = PostgresChunkRepository(session_factory)
        embedder = DeterministicFeatureHashEmbedder(dimension=384)
        service = IngestionService(
            title_repo=title_repo,
            chunk_repo=chunk_repo,
            embedder=embedder,
            source_adapters=default_source_adapters(),
        )
        queue = RedisIngestionQueue(
            client=redis_client,
            stream_key=stream_key,
            dlq_stream_key=dlq_key,
            group_name=f"grp-{run_id}",
            consumer_name="test-worker",
        )
        worker = IngestionWorker(queue=queue, service=service)

        ep1 = ProgressCursor.from_episode(1, 1)
        s2e1 = ProgressCursor.from_episode(2, 1)

        await queue.enqueue(
            IngestionJob(
                title_slug=slug,
                title_name="Stream Mystery",
                media_type=MediaType.TV_SHOW,
                unit_order=ep1.unit_order,
                unit_label=ep1.label,
                source_type="srt",
                raw_content=(
                    "1\n00:00:05,000 --> 00:00:08,000\n"
                    "Julian hands Elena a cracked brass regulator.\n"
                ),
                season_number=1,
                episode_number=1,
            )
        )
        await queue.enqueue(
            IngestionJob(
                title_slug=slug,
                title_name="Stream Mystery",
                media_type=MediaType.TV_SHOW,
                unit_order=s2e1.unit_order,
                unit_label=s2e1.label,
                source_type="markdown",
                raw_content="# Twist\nJulian is actually Elena's brother Mateo from 1994.",
                season_number=2,
                episode_number=1,
            )
        )

        handled = await worker.process_once(count=10, block_ms=100)
        assert handled == 2

        title = await title_repo.get_title_by_slug(slug)
        assert title is not None
        title_id = title.id

        # Re-ingesting identical S02E01 content should skip all duplicate embeddings.
        reingest = await service.ingest(
            IngestionJob(
                title_slug=slug,
                title_name="Stream Mystery",
                media_type=MediaType.TV_SHOW,
                unit_order=s2e1.unit_order,
                unit_label=s2e1.label,
                source_type="markdown",
                raw_content="# Twist\nJulian is actually Elena's brother Mateo from 1994.",
                season_number=2,
                episode_number=1,
            )
        )
        assert reingest.embedded_chunks == 0
        assert reingest.skipped_duplicates == 1

        # At S01E01, querying "Mateo brother" must return zero S02E01 spoilers.
        early_sparse = await chunk_repo.search_sparse(
            title_id=title.id,
            query_text="Mateo brother",
            max_unit_order=ep1.unit_order,
        )
        assert early_sparse == []

        unlocked_sparse = await chunk_repo.search_sparse(
            title_id=title.id,
            query_text="Mateo brother",
            max_unit_order=s2e1.unit_order,
        )
        assert len(unlocked_sparse) == 1
        assert unlocked_sparse[0].chunk.unit_label == "S02E01"
    finally:
        await redis_client.delete(stream_key, dlq_key)
        await redis_client.aclose()
        if title_id is not None:
            async with session_factory() as session:
                await session.execute(delete(MediaTitleORM).where(MediaTitleORM.id == title_id))
                await session.commit()
        await engine.dispose()
