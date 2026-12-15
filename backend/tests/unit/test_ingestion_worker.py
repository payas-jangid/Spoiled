"""Unit tests for IngestionWorker idempotency, DLQ routing, and acks."""

from uuid import UUID, uuid4

from app.adapters.cache.streams import serialize_ingestion_job
from app.adapters.ingest.registry import default_source_adapters
from app.domain.models import IngestionJob, MediaType, QueuedIngestionMessage
from app.services.ingestion import IngestionService
from app.workers.ingestion_worker import IngestionWorker
from tests.unit.test_ingestion_service import (
    InMemoryChunkRepo,
    InMemoryTitleRepo,
    SpyEmbedder,
)


class FakeIngestionQueue:
    def __init__(self) -> None:
        self.pending: list[QueuedIngestionMessage] = []
        self.acked: list[str] = []
        self.dlq: list[tuple[str, str, str]] = []
        self.seen_jobs: set[UUID] = set()

    async def enqueue(self, job: IngestionJob) -> str:
        msg_id = f"1-{len(self.pending) + 1}"
        self.pending.append(
            QueuedIngestionMessage(
                message_id=msg_id,
                raw_payload=serialize_ingestion_job(job),
                job=job,
            )
        )
        return msg_id

    async def read_batch(
        self,
        count: int = 10,
        block_ms: int = 500,
    ) -> list[QueuedIngestionMessage]:
        batch = self.pending[:count]
        self.pending = self.pending[count:]
        return batch

    async def ack(self, message_id: str) -> None:
        self.acked.append(message_id)

    async def send_to_dlq(self, message_id: str, payload: str, error: str) -> str:
        self.dlq.append((message_id, payload, error))
        return f"dlq-{len(self.dlq)}"

    async def mark_processed_if_new(self, job_id: UUID, ttl_seconds: int = 86_400) -> bool:
        if job_id in self.seen_jobs:
            return False
        self.seen_jobs.add(job_id)
        return True


def _build_worker() -> tuple[FakeIngestionQueue, SpyEmbedder, IngestionWorker]:
    queue = FakeIngestionQueue()
    embedder = SpyEmbedder()
    service = IngestionService(
        title_repo=InMemoryTitleRepo(),
        chunk_repo=InMemoryChunkRepo(),
        embedder=embedder,
        source_adapters=default_source_adapters(),
    )
    return queue, embedder, IngestionWorker(queue=queue, service=service)


async def test_worker_processes_job_and_deduplicates_duplicate_job_id() -> None:
    queue, embedder, worker = _build_worker()
    job_id = uuid4()
    job = IngestionJob(
        job_id=job_id,
        title_slug="demo-series",
        title_name="Demo Series",
        media_type=MediaType.TV_SHOW,
        unit_order=10001,
        unit_label="S01E01",
        source_type="markdown",
        raw_content="# Scene\nA secret message arrives at dawn.",
    )
    await queue.enqueue(job)
    await queue.enqueue(job)

    handled = await worker.process_once(count=10)

    assert handled == 2
    assert len(embedder.calls) == 1
    assert queue.acked == ["1-1", "1-2"]
    assert queue.dlq == []


async def test_worker_routes_malformed_and_unsupported_jobs_to_dlq() -> None:
    queue, _, worker = _build_worker()
    queue.pending.append(
        QueuedIngestionMessage(
            message_id="bad-json",
            raw_payload="{not valid",
            decode_error="Expecting property name",
        )
    )
    bad_source_job = IngestionJob(
        title_slug="demo-series",
        title_name="Demo Series",
        media_type=MediaType.TV_SHOW,
        unit_order=10001,
        unit_label="S01E01",
        source_type="unknown_format",
        raw_content="raw",
    )
    await queue.enqueue(bad_source_job)

    handled = await worker.process_once(count=10)

    assert handled == 2
    assert len(queue.dlq) == 2
    assert queue.dlq[0][0] == "bad-json"
    assert "Unsupported source_type" in queue.dlq[1][2]
    assert len(queue.acked) == 2
