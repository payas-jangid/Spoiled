"""Domain port protocols implemented by infrastructure adapters."""

from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from app.domain.models import (
    CatalogSearchResult,
    CatalogTitleDetails,
    EntityRelation,
    ExtractedGraphPayload,
    IngestionJob,
    MediaTitle,
    MediaType,
    MediaUnit,
    ParsedSegment,
    QueuedIngestionMessage,
    RetrievedChunk,
    SimilarTitleRecommendation,
    SpoilerRevealLog,
    StoryChunk,
    StoryEntity,
    StoryTrivia,
    TitleThemeProfile,
    WatchMessage,
    WatchRoom,
)


@dataclass(frozen=True, slots=True)
class ProbeResult:
    """Outcome of a single infrastructure readiness check."""

    name: str
    healthy: bool
    detail: str | None = None


class DependencyProbe(Protocol):
    """Port for checking readiness of an external infrastructure dependency."""

    name: str

    async def check(self) -> ProbeResult:
        """Probe the dependency and report its health."""
        ...


class TitleRepository(Protocol):
    """Persistence port for media titles and their ordered units."""

    async def upsert_title(self, title: MediaTitle) -> MediaTitle:
        """Create or update a media title by slug."""
        ...

    async def get_title_by_id(self, title_id: UUID) -> MediaTitle | None:
        """Fetch a title by UUID."""
        ...

    async def get_title_by_slug(self, slug: str) -> MediaTitle | None:
        """Fetch a title by its URL slug."""
        ...

    async def list_titles(self) -> list[MediaTitle]:
        """List all indexed media titles."""
        ...

    async def upsert_unit(self, unit: MediaUnit) -> MediaUnit:
        """Create or update a media unit uniquely keyed by (title_id, unit_order)."""
        ...

    async def list_units(self, title_id: UUID) -> list[MediaUnit]:
        """Return all units for a title ordered ascending by unit_order."""
        ...


class ChunkRepository(Protocol):
    """Persistence and spoiler-gated retrieval port for story chunks."""

    async def upsert_chunks(self, chunks: Sequence[StoryChunk]) -> int:
        """Insert or update chunks and return the number of affected rows."""
        ...

    async def get_existing_hashes(self, title_id: UUID, unit_id: UUID) -> set[str]:
        """Return known content hashes for incremental deduplication."""
        ...

    async def delete_unit_chunks(self, unit_id: UUID) -> int:
        """Delete all chunks belonging to a specific unit."""
        ...

    async def search_dense(
        self,
        title_id: UUID,
        query_embedding: Sequence[float],
        max_unit_order: int,
        limit: int = 20,
    ) -> list[RetrievedChunk]:
        """Vector similarity search strictly filtered to unit_order <= max_unit_order."""
        ...

    async def search_sparse(
        self,
        title_id: UUID,
        query_text: str,
        max_unit_order: int,
        limit: int = 20,
    ) -> list[RetrievedChunk]:
        """Full-text keyword search strictly filtered to unit_order <= max_unit_order."""
        ...


class EmbeddingProvider(Protocol):
    """Port for turning text chunks or queries into dense embedding vectors."""

    dimension: int

    async def embed_texts(self, texts: Sequence[str]) -> list[list[float]]:
        """Return one embedding vector per input string."""
        ...


class LLMProvider(Protocol):
    """Port for LLM text generation and token streaming."""

    async def generate_text(self, system_prompt: str, user_prompt: str) -> str:
        """Generate a complete response string."""
        ...

    def stream_text(self, system_prompt: str, user_prompt: str) -> AsyncIterator[str]:
        """Stream response tokens asynchronously."""
        ...


class RerankerProvider(Protocol):
    """Port for reranking candidate chunks after hybrid retrieval."""

    async def rerank(
        self,
        query: str,
        candidates: Sequence[RetrievedChunk],
        top_k: int,
    ) -> list[RetrievedChunk]:
        """Score and return up to top_k reranked chunks."""
        ...


class CacheStore(Protocol):
    """Port for caching query results with TTL."""

    async def get(self, key: str) -> str | None:
        """Fetch a cached value if present and unexpired."""
        ...

    async def set(self, key: str, value: str, ttl_seconds: int) -> None:
        """Store a value with a time-to-live in seconds."""
        ...


class IngestionSourceAdapter(Protocol):
    """Port for parsing raw source text (.srt, markdown, json) into segments."""

    source_type: str

    def parse(self, raw_content: str) -> list[ParsedSegment]:
        """Parse raw text into ordered narrative segments."""
        ...


class IngestionQueue(Protocol):
    """Port for durable async ingestion job queueing with idempotency and DLQ."""

    async def enqueue(self, job: IngestionJob) -> str:
        """Enqueue an ingestion job and return the broker message ID."""
        ...

    async def read_batch(
        self,
        count: int = 10,
        block_ms: int = 500,
    ) -> list[QueuedIngestionMessage]:
        """Read pending or new messages for the worker consumer group."""
        ...

    async def ack(self, message_id: str) -> None:
        """Acknowledge successful or dead-lettered processing of a message."""
        ...

    async def send_to_dlq(self, message_id: str, payload: str, error: str) -> str:
        """Push an unrecoverable message onto the dead-letter stream."""
        ...

    async def mark_processed_if_new(self, job_id: UUID, ttl_seconds: int = 86_400) -> bool:
        """Atomically record job_id as processed; return False if already processed."""
        ...


class GraphRepository(Protocol):
    """Persistence and spoiler-gated query port for story entities and relations."""

    async def upsert_entities(self, entities: Sequence[StoryEntity]) -> list[StoryEntity]:
        """Upsert entities per (title_id, normalized_name), keeping earliest introduction."""
        ...

    async def upsert_relations(self, relations: Sequence[EntityRelation]) -> int:
        """Upsert directed entity relationships idempotently."""
        ...

    async def get_visible_graph(
        self,
        title_id: UUID,
        max_unit_order: int,
    ) -> tuple[list[StoryEntity], list[EntityRelation]]:
        """Return entities and relations visible strictly at or before max_unit_order."""
        ...


class GraphExtractor(Protocol):
    """Port for extracting structured entities and relations from unit text."""

    async def extract(
        self,
        title_name: str,
        unit_label: str,
        raw_content: str,
    ) -> ExtractedGraphPayload:
        """Extract validated entities and relationships from story text."""
        ...


class WatchClubRepository(Protocol):
    """Persistence port for watch-club rooms, messages, and spoiler reveal audits."""

    async def create_or_get_room(self, room: WatchRoom) -> WatchRoom:
        """Create a room or return existing room for (title_id, slug)."""
        ...

    async def get_room(self, room_id: UUID) -> WatchRoom | None:
        """Fetch a watch-club room by ID."""
        ...

    async def list_rooms(self, title_id: UUID) -> list[WatchRoom]:
        """List all watch-club rooms belonging to a title."""
        ...

    async def save_message(self, message: WatchMessage) -> WatchMessage:
        """Persist a new watch-club message."""
        ...

    async def get_message(self, room_id: UUID, message_id: UUID) -> WatchMessage | None:
        """Fetch a specific message inside a room."""
        ...

    async def list_messages(self, room_id: UUID, limit: int = 50) -> list[WatchMessage]:
        """List recent room messages ordered chronologically."""
        ...

    async def record_reveal(self, reveal: SpoilerRevealLog) -> SpoilerRevealLog:
        """Persist an audit entry for an explicit spoiler reveal."""
        ...

    async def list_revealed_message_ids(self, room_id: UUID, viewer_id: str) -> set[UUID]:
        """Return message IDs explicitly revealed by viewer_id inside room_id."""
        ...


class EventBus(Protocol):
    """Pub/Sub port for real-time watch-club fan-out across workers."""

    async def publish(self, channel: str, payload: str) -> None:
        """Publish an event payload onto a channel."""
        ...

    def subscribe(self, channel: str) -> AsyncIterator[str]:
        """Subscribe to payloads published on a channel."""
        ...


class MetricsRecorder(Protocol):
    """Port for recording retrieval, Q&A cache/TTFT, and spoiler-masking metrics."""

    def record_retrieval(self, duration_seconds: float) -> None:
        """Record hybrid retrieval latency in seconds."""
        ...

    def record_qa_outcome(self, outcome: str) -> None:
        """Record Q&A outcome ('cache_hit', 'generated', 'abstained')."""
        ...

    def record_ttft(self, duration_seconds: float) -> None:
        """Record time-to-first-token latency in seconds for streaming responses."""
        ...

    def record_llm_error(self, provider: str) -> None:
        """Increment upstream LLM failure counter."""
        ...

    def record_masked_spoiler(self) -> None:
        """Increment counter when a watch-club message is masked for a viewer."""
        ...


class TriviaRepository(Protocol):
    """Persistence and spoiler-gated query port for story trivia items."""

    async def upsert_trivia(self, trivia: StoryTrivia) -> StoryTrivia:
        """Create or update a progress-gated trivia entry idempotently."""
        ...

    async def list_visible_trivia(
        self,
        title_id: UUID,
        max_unit_order: int,
    ) -> list[StoryTrivia]:
        """Return trivia entries revealed strictly at or before max_unit_order."""
        ...

    async def count_locked_trivia(self, title_id: UUID, max_unit_order: int) -> int:
        """Count future trivia items strictly ahead of max_unit_order without leaking text."""
        ...


class TitleSimilarityRepository(Protocol):
    """Persistence and pgvector similarity port for spoiler-free title themes."""

    async def upsert_theme_profile(self, profile: TitleThemeProfile) -> TitleThemeProfile:
        """Persist or update spoiler-free genres, moods, and theme embedding."""
        ...

    async def get_theme_profile(self, title_id: UUID) -> TitleThemeProfile | None:
        """Fetch the theme profile for a single indexed title."""
        ...

    async def find_similar_titles(
        self,
        title_id: UUID,
        limit: int = 6,
    ) -> list[tuple[MediaTitle, TitleThemeProfile, float]]:
        """Return closest indexed titles by pgvector cosine similarity excluding title_id."""
        ...


class ExternalMediaCatalogProvider(Protocol):
    """Port for external movie/series search & recommendations (e.g. TMDB or Mock)."""

    async def search_titles(
        self,
        query: str,
        media_type: MediaType | None = None,
        limit: int = 8,
    ) -> list[CatalogSearchResult]:
        """Search external media metadata catalog by title keyword."""
        ...

    async def get_similar_titles(
        self,
        title_name: str,
        media_type: MediaType,
        limit: int = 6,
    ) -> list[SimilarTitleRecommendation]:
        """Fetch non-spoiler recommendations similar to title_name."""
        ...

    async def get_title_details(
        self,
        external_id: str,
        media_type: MediaType,
    ) -> CatalogTitleDetails | None:
        """Fetch runtime checkpoints/episodes and billed cast portraits for import."""
        ...
