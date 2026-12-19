"""Redis Streams implementation of IngestionQueue with consumer groups, idempotency, and DLQ."""

import json
from dataclasses import asdict
from uuid import UUID

import redis.asyncio as redis
from redis.exceptions import ResponseError

from app.domain.models import IngestionJob, MediaType, QueuedIngestionMessage

DEFAULT_STREAM_KEY = "spoiled:ingestion_jobs"
DEFAULT_DLQ_STREAM_KEY = "spoiled:ingestion_jobs:dlq"
DEFAULT_CONSUMER_GROUP = "spoiled_workers"
DEFAULT_IDEMPOTENCY_PREFIX = "spoiled:ingestion:done:"


def serialize_ingestion_job(job: IngestionJob) -> str:
    """Serialize an IngestionJob dataclass into a JSON payload."""
    payload = asdict(job)
    payload["job_id"] = str(job.job_id)
    payload["media_type"] = str(job.media_type)
    return json.dumps(payload, separators=(",", ":"))


def deserialize_ingestion_job(raw_payload: str) -> IngestionJob:
    """Deserialize a JSON string back into a validated IngestionJob."""
    data = json.loads(raw_payload)
    return IngestionJob(
        job_id=UUID(data["job_id"]),
        title_slug=data["title_slug"],
        title_name=data["title_name"],
        media_type=MediaType(data["media_type"]),
        unit_order=int(data["unit_order"]),
        unit_label=data["unit_label"],
        raw_content=data["raw_content"],
        source_type=data.get("source_type", "markdown"),
        unit_name=data.get("unit_name", ""),
        title_description=data.get("title_description", ""),
        season_number=data.get("season_number"),
        episode_number=data.get("episode_number"),
        chapter_number=data.get("chapter_number"),
        poster_url=data.get("poster_url"),
    )


class RedisIngestionQueue:
    """Durable Redis Streams queue implementing IngestionQueue."""

    def __init__(
        self,
        client: redis.Redis,
        stream_key: str = DEFAULT_STREAM_KEY,
        dlq_stream_key: str = DEFAULT_DLQ_STREAM_KEY,
        group_name: str = DEFAULT_CONSUMER_GROUP,
        consumer_name: str = "worker-1",
    ) -> None:
        self._client = client
        self._stream_key = stream_key
        self._dlq_stream_key = dlq_stream_key
        self._group_name = group_name
        self._consumer_name = consumer_name

    async def ensure_group(self) -> None:
        """Create the stream and consumer group idempotently."""
        try:
            await self._client.xgroup_create(
                name=self._stream_key,
                groupname=self._group_name,
                id="0",
                mkstream=True,
            )
        except ResponseError as exc:
            if "BUSYGROUP" not in str(exc):
                raise

    async def enqueue(self, job: IngestionJob) -> str:
        """Push an IngestionJob onto the Redis stream."""
        payload = serialize_ingestion_job(job)
        msg_id = await self._client.xadd(
            self._stream_key,
            {"job_id": str(job.job_id), "payload": payload},
        )
        return msg_id.decode() if isinstance(msg_id, bytes) else str(msg_id)

    async def read_batch(
        self,
        count: int = 10,
        block_ms: int = 500,
    ) -> list[QueuedIngestionMessage]:
        """Read unconsumed messages from the consumer group."""
        await self.ensure_group()
        response = await self._client.xreadgroup(
            groupname=self._group_name,
            consumername=self._consumer_name,
            streams={self._stream_key: ">"},
            count=count,
            block=block_ms,
        )
        messages: list[QueuedIngestionMessage] = []
        for _stream, entries in response:
            for raw_id, fields in entries:
                message_id = raw_id.decode() if isinstance(raw_id, bytes) else str(raw_id)
                decoded_fields = {
                    (k.decode() if isinstance(k, bytes) else str(k)): (
                        v.decode() if isinstance(v, bytes) else str(v)
                    )
                    for k, v in fields.items()
                }
                raw_payload = decoded_fields.get("payload", "")
                try:
                    job = deserialize_ingestion_job(raw_payload)
                    messages.append(
                        QueuedIngestionMessage(
                            message_id=message_id,
                            raw_payload=raw_payload,
                            job=job,
                        )
                    )
                except Exception as exc:  # noqa: BLE001
                    messages.append(
                        QueuedIngestionMessage(
                            message_id=message_id,
                            raw_payload=raw_payload,
                            decode_error=str(exc),
                        )
                    )
        return messages

    async def ack(self, message_id: str) -> None:
        """Acknowledge message completion in the consumer group."""
        await self._client.xack(self._stream_key, self._group_name, message_id)

    async def send_to_dlq(self, message_id: str, payload: str, error: str) -> str:
        """Record an unrecoverable failure into the dead-letter stream."""
        dlq_id = await self._client.xadd(
            self._dlq_stream_key,
            {"original_id": message_id, "payload": payload, "error": error},
        )
        return dlq_id.decode() if isinstance(dlq_id, bytes) else str(dlq_id)

    async def mark_processed_if_new(self, job_id: UUID, ttl_seconds: int = 86_400) -> bool:
        """Atomically record job_id via SET NX EX; return False if already seen."""
        key = f"{DEFAULT_IDEMPOTENCY_PREFIX}{job_id}"
        created = await self._client.set(key, "1", nx=True, ex=ttl_seconds)
        return bool(created)
