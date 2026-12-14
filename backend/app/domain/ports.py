"""Domain port protocols implemented by infrastructure adapters."""

from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from app.domain.models import MediaTitle, MediaUnit, RetrievedChunk, StoryChunk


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
