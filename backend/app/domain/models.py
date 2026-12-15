"""Pure domain models and spoiler-boundary invariants."""

import hashlib
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from uuid import UUID, uuid4

from app.domain.errors import InvalidProgressError, SpoilerBoundaryError

SEASON_ORDER_MULTIPLIER = 10_000


class MediaType(StrEnum):
    """Supported story formats."""

    TV_SHOW = "tv_show"
    ANIME = "anime"
    BOOK = "book"
    MANGA = "manga"


def compute_content_hash(title_id: UUID, unit_order: int, content: str) -> str:
    """Compute a deterministic SHA-256 digest for chunk deduplication within a unit."""
    normalized = " ".join(content.split())
    payload = f"{title_id}:{unit_order}:{normalized}".encode()
    return hashlib.sha256(payload).hexdigest()


@dataclass(frozen=True, slots=True, order=True)
class ProgressCursor:
    """Monotonic progression marker preventing retrieval beyond the user's position."""

    unit_order: int
    label: str = field(compare=False)

    def __post_init__(self) -> None:
        if self.unit_order < 1:
            raise InvalidProgressError("unit_order must be >= 1")
        if not self.label.strip():
            raise InvalidProgressError("label must not be empty")

    @classmethod
    def from_episode(cls, season: int, episode: int) -> "ProgressCursor":
        """Build a monotonic cursor from season and episode numbers."""
        if season < 1:
            raise InvalidProgressError("season must be >= 1")
        if episode < 1 or episode >= SEASON_ORDER_MULTIPLIER:
            raise InvalidProgressError(
                f"episode must be between 1 and {SEASON_ORDER_MULTIPLIER - 1}"
            )
        order = (season * SEASON_ORDER_MULTIPLIER) + episode
        return cls(unit_order=order, label=f"S{season:02d}E{episode:02d}")

    @classmethod
    def from_chapter(cls, chapter: int) -> "ProgressCursor":
        """Build a monotonic cursor from a sequential chapter number."""
        if chapter < 1:
            raise InvalidProgressError("chapter must be >= 1")
        return cls(unit_order=chapter, label=f"Ch. {chapter}")

    def allows(self, target_unit_order: int) -> bool:
        """Return True iff target_unit_order does not exceed the current cursor."""
        if target_unit_order < 1:
            raise InvalidProgressError("target_unit_order must be >= 1")
        return target_unit_order <= self.unit_order

    def assert_allows(self, target_unit_order: int) -> None:
        """Raise SpoilerBoundaryError if target_unit_order is ahead of the cursor."""
        if not self.allows(target_unit_order):
            raise SpoilerBoundaryError(
                f"Unit order {target_unit_order} exceeds user progress {self.label} "
                f"({self.unit_order})"
            )


@dataclass(frozen=True, slots=True)
class MediaTitle:
    """A show, anime, book, or manga series indexed in Spoiled."""

    slug: str
    name: str
    media_type: MediaType
    description: str = ""
    id: UUID = field(default_factory=uuid4)
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))


@dataclass(frozen=True, slots=True)
class MediaUnit:
    """An individual episode or chapter belonging to a MediaTitle."""

    title_id: UUID
    unit_order: int
    label: str
    name: str = ""
    season_number: int | None = None
    episode_number: int | None = None
    chapter_number: int | None = None
    id: UUID = field(default_factory=uuid4)

    def __post_init__(self) -> None:
        if self.unit_order < 1:
            raise InvalidProgressError("MediaUnit unit_order must be >= 1")


@dataclass(frozen=True, slots=True)
class StoryChunk:
    """An indexed, progress-pinned segment of story content."""

    title_id: UUID
    unit_id: UUID
    unit_order: int
    unit_label: str
    chunk_index: int
    content: str
    content_hash: str
    source_type: str = "recap"
    scene_ref: str | None = None
    embedding: tuple[float, ...] | None = None
    id: UUID = field(default_factory=uuid4)
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))

    def __post_init__(self) -> None:
        if self.unit_order < 1:
            raise InvalidProgressError("StoryChunk unit_order must be >= 1")
        if self.chunk_index < 0:
            raise InvalidProgressError("StoryChunk chunk_index must be >= 0")


@dataclass(frozen=True, slots=True)
class RetrievedChunk:
    """A retrieved StoryChunk annotated with search ranks and fused relevance score."""

    chunk: StoryChunk
    dense_rank: int | None = None
    sparse_rank: int | None = None
    score: float = 0.0


@dataclass(frozen=True, slots=True)
class ParsedSegment:
    """A normalized narrative block produced by an IngestionSourceAdapter."""

    text: str
    source_type: str
    scene_ref: str | None = None


@dataclass(frozen=True, slots=True)
class IngestionJob:
    """Unit-level content ingestion request processed synchronously or via queue."""

    title_slug: str
    title_name: str
    media_type: MediaType
    unit_order: int
    unit_label: str
    raw_content: str
    source_type: str = "markdown"
    unit_name: str = ""
    title_description: str = ""
    season_number: int | None = None
    episode_number: int | None = None
    chapter_number: int | None = None
    job_id: UUID = field(default_factory=uuid4)

    def __post_init__(self) -> None:
        if self.unit_order < 1:
            raise InvalidProgressError("IngestionJob unit_order must be >= 1")
        if not self.title_slug.strip():
            raise InvalidProgressError("IngestionJob title_slug must not be empty")


@dataclass(frozen=True, slots=True)
class QueuedIngestionMessage:
    """A stream message containing a serialized or decoded IngestionJob."""

    message_id: str
    raw_payload: str
    job: IngestionJob | None = None
    decode_error: str | None = None


@dataclass(frozen=True, slots=True)
class IngestionResult:
    """Summary returned after ingesting and deduplicating a unit's chunks."""

    title_id: UUID
    unit_id: UUID
    unit_label: str
    total_chunks: int
    embedded_chunks: int
    skipped_duplicates: int


@dataclass(frozen=True, slots=True)
class Citation:
    """Grounded citation linking a claim back to a specific unit and scene."""

    chunk_id: UUID
    unit_order: int
    unit_label: str
    excerpt: str
    score: float
    scene_ref: str | None = None


@dataclass(frozen=True, slots=True)
class AnswerResponse:
    """Complete spoiler-safe Q&A answer with verified citations."""

    title_slug: str
    cursor_label: str
    cursor_unit_order: int
    answer: str
    abstained: bool
    cached: bool
    citations: tuple[Citation, ...] = ()


@dataclass(frozen=True, slots=True)
class AnswerStreamEvent:
    """Server-sent streaming event emitted during Q&A generation."""

    event_type: str
    token: str | None = None
    response: AnswerResponse | None = None
