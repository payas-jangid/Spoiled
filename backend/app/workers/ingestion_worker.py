"""Async background worker consuming ingestion jobs from IngestionQueue."""

import asyncio
import logging

import redis.asyncio as redis

from app.adapters.cache.streams import RedisIngestionQueue
from app.adapters.db.repositories import PostgresChunkRepository, PostgresTitleRepository
from app.adapters.db.session import build_engine, build_session_factory
from app.adapters.embeddings.factory import build_embedding_provider
from app.adapters.ingest.registry import default_source_adapters
from app.config import get_settings
from app.domain.ports import IngestionQueue
from app.services.ingestion import IngestionService

logger = logging.getLogger(__name__)


class IngestionWorker:
    """Consumes queued ingestion jobs with idempotency and DLQ routing."""

    def __init__(self, queue: IngestionQueue, service: IngestionService) -> None:
        self._queue = queue
        self._service = service

    async def process_once(self, count: int = 10, block_ms: int = 500) -> int:
        """Read and process a single batch of queued jobs; return count handled."""
        batch = await self._queue.read_batch(count=count, block_ms=block_ms)
        handled = 0

        for msg in batch:
            handled += 1
            if msg.decode_error or msg.job is None:
                await self._queue.send_to_dlq(
                    msg.message_id,
                    msg.raw_payload,
                    msg.decode_error or "Missing job payload",
                )
                await self._queue.ack(msg.message_id)
                continue

            is_new = await self._queue.mark_processed_if_new(msg.job.job_id)
            if not is_new:
                logger.info("Skipping duplicate ingestion job %s", msg.job.job_id)
                await self._queue.ack(msg.message_id)
                continue

            try:
                await self._service.ingest(msg.job)
            except Exception as exc:  # noqa: BLE001
                logger.exception("Ingestion failed for job %s", msg.job.job_id)
                await self._queue.send_to_dlq(msg.message_id, msg.raw_payload, str(exc))
            finally:
                await self._queue.ack(msg.message_id)

        return handled

    async def run_forever(self, stop_event: asyncio.Event | None = None) -> None:
        """Continuously process ingestion jobs until stop_event is set."""
        stopper = stop_event or asyncio.Event()
        while not stopper.is_set():
            await self.process_once()


async def run_worker() -> None:
    """Bootstrap dependencies and run the Redis Streams ingestion worker."""
    settings = get_settings()
    engine = build_engine(settings.database_url)
    session_factory = build_session_factory(engine)
    redis_client = redis.from_url(settings.redis_url)

    try:
        queue = RedisIngestionQueue(client=redis_client)
        await queue.ensure_group()
        service = IngestionService(
            title_repo=PostgresTitleRepository(session_factory),
            chunk_repo=PostgresChunkRepository(session_factory),
            embedder=build_embedding_provider(settings),
            source_adapters=default_source_adapters(),
        )
        worker = IngestionWorker(queue=queue, service=service)
        await worker.run_forever()
    finally:
        await redis_client.aclose()
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(run_worker())
