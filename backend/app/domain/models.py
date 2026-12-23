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
    MOVIE = "movie"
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

    @classmethod
    def from_timestamp(cls, minutes: int) -> "ProgressCursor":
        """Build a monotonic cursor from elapsed movie runtime in minutes."""
        if minutes < 1:
            raise InvalidProgressError("minutes must be >= 1")
        hours, mins = divmod(minutes, 60)
        return cls(unit_order=minutes, label=f"{hours:02d}:{mins:02d}:00")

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
    poster_url: str | None = None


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
    poster_url: str | None = None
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


def normalize_entity_name(name: str) -> str:
    """Normalize an entity name for case-insensitive graph node deduplication."""
    return " ".join(name.lower().split())


@dataclass(frozen=True, slots=True)
class StoryEntity:
    """Character, faction, location, or artifact pinned to its introduction unit."""

    title_id: UUID
    canonical_name: str
    entity_type: str
    introduced_at_unit_order: int
    introduced_unit_label: str
    description: str = ""
    id: UUID = field(default_factory=uuid4)
    image_url: str | None = None

    def __post_init__(self) -> None:
        if self.introduced_at_unit_order < 1:
            raise InvalidProgressError("introduced_at_unit_order must be >= 1")
        if not self.canonical_name.strip():
            raise InvalidProgressError("canonical_name must not be empty")


@dataclass(frozen=True, slots=True)
class EntityRelation:
    """Directed story relationship visible from revealed_at until valid_until."""

    title_id: UUID
    source_entity_id: UUID
    target_entity_id: UUID
    relation_type: str
    summary: str
    revealed_at_unit_order: int
    revealed_unit_label: str
    valid_until_unit_order: int | None = None
    id: UUID = field(default_factory=uuid4)

    def __post_init__(self) -> None:
        if self.revealed_at_unit_order < 1:
            raise InvalidProgressError("revealed_at_unit_order must be >= 1")
        if (
            self.valid_until_unit_order is not None
            and self.valid_until_unit_order <= self.revealed_at_unit_order
        ):
            raise InvalidProgressError(
                "valid_until_unit_order must be greater than revealed_at_unit_order"
            )

    def is_visible_at(self, cursor_unit_order: int) -> bool:
        """Return True iff fact is revealed and not superseded at cursor_unit_order."""
        if self.revealed_at_unit_order > cursor_unit_order:
            return False
        if self.valid_until_unit_order is not None:
            return cursor_unit_order < self.valid_until_unit_order
        return True


@dataclass(frozen=True, slots=True)
class StoryGraph:
    """Progress-sliced character and relationship snapshot."""

    title_slug: str
    cursor_label: str
    cursor_unit_order: int
    entities: tuple[StoryEntity, ...] = ()
    relations: tuple[EntityRelation, ...] = ()


@dataclass(frozen=True, slots=True)
class ExtractedEntity:
    """Entity candidate extracted from a single episode or chapter."""

    name: str
    entity_type: str = "character"
    description: str = ""
    image_url: str | None = None


@dataclass(frozen=True, slots=True)
class ExtractedRelation:
    """Relationship candidate extracted from a single episode or chapter."""

    source_name: str
    target_name: str
    relation_type: str
    summary: str
    valid_until_unit_order: int | None = None


@dataclass(frozen=True, slots=True)
class ExtractedGraphPayload:
    """Validated graph extraction payload returned by GraphExtractor."""

    entities: tuple[ExtractedEntity, ...] = ()
    relations: tuple[ExtractedRelation, ...] = ()


@dataclass(frozen=True, slots=True)
class GraphIngestResult:
    """Summary after upserting extracted graph nodes and edges."""

    title_id: UUID
    unit_order: int
    unit_label: str
    entities_upserted: int
    relations_upserted: int


@dataclass(frozen=True, slots=True)
class WatchRoom:
    """A spoiler-safe discussion room scoped to a MediaTitle."""

    title_id: UUID
    slug: str
    name: str
    id: UUID = field(default_factory=uuid4)
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))


@dataclass(frozen=True, slots=True)
class ViewerWatchMessage:
    """Viewer-projected watch-club message with future spoiler bodies redacted."""

    id: UUID
    room_id: UUID
    author: str
    spoiler_unit_order: int
    spoiler_unit_label: str
    locked: bool
    body: str | None
    revealed: bool
    created_at: datetime


@dataclass(frozen=True, slots=True)
class WatchMessage:
    """Persisted watch-club message pinned to the poster's spoiler_unit_order."""

    room_id: UUID
    title_id: UUID
    author: str
    body: str
    spoiler_unit_order: int
    spoiler_unit_label: str
    id: UUID = field(default_factory=uuid4)
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))

    def __post_init__(self) -> None:
        if self.spoiler_unit_order < 1:
            raise InvalidProgressError("spoiler_unit_order must be >= 1")
        if not self.author.strip():
            raise InvalidProgressError("author must not be empty")
        if not self.body.strip():
            raise InvalidProgressError("body must not be empty")

    def for_viewer(
        self,
        cursor: ProgressCursor,
        revealed_ids: set[UUID] | None = None,
    ) -> ViewerWatchMessage:
        """Project message for a viewer, redacting body when spoiler exceeds cursor."""
        if cursor.allows(self.spoiler_unit_order):
            return ViewerWatchMessage(
                id=self.id,
                room_id=self.room_id,
                author=self.author,
                spoiler_unit_order=self.spoiler_unit_order,
                spoiler_unit_label=self.spoiler_unit_label,
                locked=False,
                body=self.body,
                revealed=False,
                created_at=self.created_at,
            )
        if revealed_ids and self.id in revealed_ids:
            return ViewerWatchMessage(
                id=self.id,
                room_id=self.room_id,
                author=self.author,
                spoiler_unit_order=self.spoiler_unit_order,
                spoiler_unit_label=self.spoiler_unit_label,
                locked=False,
                body=self.body,
                revealed=True,
                created_at=self.created_at,
            )
        return ViewerWatchMessage(
            id=self.id,
            room_id=self.room_id,
            author=self.author,
            spoiler_unit_order=self.spoiler_unit_order,
            spoiler_unit_label=self.spoiler_unit_label,
            locked=True,
            body=None,
            revealed=False,
            created_at=self.created_at,
        )


@dataclass(frozen=True, slots=True)
class SpoilerRevealLog:
    """Audit record when a viewer explicitly unlocks a future-episode message."""

    room_id: UUID
    message_id: UUID
    viewer_id: str
    viewer_unit_order: int
    message_unit_order: int
    id: UUID = field(default_factory=uuid4)
    revealed_at: datetime = field(default_factory=lambda: datetime.now(UTC))


@dataclass(frozen=True, slots=True)
class EvalCase:
    """Single golden Q&A or adversarial spoiler-probe evaluation test case."""

    case_id: str
    kind: str
    title_slug: str
    cursor_unit_order: int
    cursor_label: str
    query: str
    expected_unit_labels: tuple[str, ...] = ()
    expected_terms: tuple[str, ...] = ()
    forbidden_spoiler_terms: tuple[str, ...] = ()
    forbidden_unit_labels: tuple[str, ...] = ()
    expect_abstain: bool | None = None


@dataclass(frozen=True, slots=True)
class EvalCaseResult:
    """Per-case evaluation metrics including hit, MRR, grounding, and spoiler check."""

    case_id: str
    kind: str
    passed: bool
    hit_at_k: bool
    reciprocal_rank: float
    spoiler_leaked: bool
    citation_grounded: bool
    abstained: bool
    latency_ms: float
    detail: str = ""


@dataclass(frozen=True, slots=True)
class EvalSummary:
    """Aggregated evaluation report across the entire golden and adversarial suite."""

    total_cases: int
    qa_cases: int
    spoiler_probe_cases: int
    recall_at_k: float
    mrr: float
    citation_grounding_rate: float
    spoiler_leakage_rate: float
    abstention_accuracy: float
    avg_latency_ms: float
    results: tuple[EvalCaseResult, ...] = ()


class TriviaCategory(StrEnum):
    """Supported trivia & easter-egg categories."""

    PRODUCTION = "production"
    EASTER_EGG = "easter_egg"
    CALLBACK = "callback"
    QUIZ = "quiz"


@dataclass(frozen=True, slots=True)
class StoryTrivia:
    """Progress-gated trivia nugget, easter egg, or mini-quiz pinned to a unit."""

    title_id: UUID
    category: TriviaCategory
    prompt: str
    fact: str
    revealed_at_unit_order: int
    revealed_unit_label: str
    scene_ref: str | None = None
    author: str = "Spoiled Curated"
    id: UUID = field(default_factory=uuid4)
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))

    def __post_init__(self) -> None:
        if self.revealed_at_unit_order < 1:
            raise InvalidProgressError("revealed_at_unit_order must be >= 1")
        if not self.prompt.strip():
            raise InvalidProgressError("trivia prompt must not be empty")
        if not self.fact.strip():
            raise InvalidProgressError("trivia fact must not be empty")

    def is_visible_at(self, cursor_unit_order: int) -> bool:
        """Return True iff trivia card has been unlocked at cursor_unit_order."""
        return self.revealed_at_unit_order <= cursor_unit_order


@dataclass(frozen=True, slots=True)
class TriviaFeed:
    """Progress-sliced trivia feed including hidden future count."""

    title_slug: str
    cursor_label: str
    cursor_unit_order: int
    items: tuple[StoryTrivia, ...] = ()
    locked_count: int = 0


@dataclass(frozen=True, slots=True)
class TitleThemeProfile:
    """Spoiler-free genre, mood, and vector metadata for similarity matching."""

    title_id: UUID
    genres: tuple[str, ...] = ()
    mood_tags: tuple[str, ...] = ()
    spoiler_free_pitch: str = ""
    theme_embedding: tuple[float, ...] | None = None
    updated_at: datetime = field(default_factory=lambda: datetime.now(UTC))


@dataclass(frozen=True, slots=True)
class SimilarTitleRecommendation:
    """Recommended movie, show, or book similar in tone without plot spoilers."""

    slug: str
    name: str
    media_type: MediaType
    description: str
    genres: tuple[str, ...] = ()
    mood_tags: tuple[str, ...] = ()
    match_reason: str = ""
    similarity_score: float = 0.0
    source: str = "local_pgvector"
    in_library: bool = True
    external_id: str | None = None
    poster_url: str | None = None


@dataclass(frozen=True, slots=True)
class CatalogSearchResult:
    """External or local catalog search candidate available to import into Spoiled."""

    external_id: str
    slug: str
    name: str
    media_type: MediaType
    description: str
    genres: tuple[str, ...] = ()
    release_year: str | None = None
    poster_url: str | None = None
    source: str = "mock"


@dataclass(frozen=True, slots=True)
class CatalogUnitSpec:
    """Checkpoint or episode metadata imported from an external catalog."""

    unit_order: int
    unit_label: str
    unit_name: str = ""
    season_number: int | None = None
    episode_number: int | None = None
    raw_content: str = ""


@dataclass(frozen=True, slots=True)
class CatalogCastMember:
    """Spoiler-free billed cast entry imported from an external catalog."""

    character_name: str
    actor_name: str = ""
    image_url: str | None = None
    order: int = 0


@dataclass(frozen=True, slots=True)
class CatalogTitleDetails:
    """Rich metadata, timeline units, and cast fetched prior to library import."""

    external_id: str
    slug: str
    name: str
    media_type: MediaType
    description: str
    genres: tuple[str, ...] = ()
    release_year: str | None = None
    poster_url: str | None = None
    runtime_minutes: int | None = None
    units: tuple[CatalogUnitSpec, ...] = ()
    cast: tuple[CatalogCastMember, ...] = ()
    source: str = "mock"


@dataclass(frozen=True, slots=True)
class CatalogImportResult:
    """Summary returned after importing a title, its checkpoints, and cast."""

    title_slug: str
    title_name: str
    media_type: MediaType
    poster_url: str | None = None
    units_imported: int = 0
    characters_imported: int = 0
    first_unit_order: int = 1
    first_unit_label: str = ""
    source: str = "mock"
