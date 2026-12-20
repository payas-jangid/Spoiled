"""PostgreSQL ORM models with pgvector and tsvector indexing."""

from datetime import datetime
from uuid import UUID

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    Computed,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import TSVECTOR
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.adapters.db.session import Base

DEFAULT_EMBEDDING_DIMENSION = 384


class MediaTitleORM(Base):
    """Persistent representation of a show, anime, book, or manga title."""

    __tablename__ = "media_titles"

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    slug: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(256), nullable=False)
    media_type: Mapped[str] = mapped_column(String(32), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    poster_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class MediaUnitORM(Base):
    """Persistent representation of an episode or chapter ordered within a title."""

    __tablename__ = "media_units"
    __table_args__ = (
        UniqueConstraint("title_id", "unit_order", name="uq_media_units_title_order"),
        Index("ix_media_units_title_order", "title_id", "unit_order"),
    )

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    title_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("media_titles.id", ondelete="CASCADE"),
        nullable=False,
    )
    unit_order: Mapped[int] = mapped_column(Integer, nullable=False)
    label: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(256), nullable=False, default="")
    season_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    episode_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    chapter_number: Mapped[int | None] = mapped_column(Integer, nullable=True)


class StoryChunkORM(Base):
    """Progress-pinned text chunks indexed for hybrid vector + full-text search."""

    __tablename__ = "story_chunks"
    __table_args__ = (
        UniqueConstraint("unit_id", "content_hash", name="uq_story_chunks_unit_hash"),
        Index("ix_story_chunks_title_unit_order", "title_id", "unit_order"),
        Index("ix_story_chunks_search_vector", "search_vector", postgresql_using="gin"),
        Index(
            "ix_story_chunks_embedding_hnsw",
            "embedding",
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
    )

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    title_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("media_titles.id", ondelete="CASCADE"),
        nullable=False,
    )
    unit_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("media_units.id", ondelete="CASCADE"),
        nullable=False,
    )
    unit_order: Mapped[int] = mapped_column(Integer, nullable=False)
    unit_label: Mapped[str] = mapped_column(String(32), nullable=False)
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    source_type: Mapped[str] = mapped_column(String(32), nullable=False)
    scene_ref: Mapped[str | None] = mapped_column(String(128), nullable=True)
    embedding: Mapped[list[float] | None] = mapped_column(
        Vector(DEFAULT_EMBEDDING_DIMENSION),
        nullable=True,
    )
    search_vector: Mapped[str | None] = mapped_column(
        TSVECTOR,
        Computed("to_tsvector('english', coalesce(content, ''))", persisted=True),
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class StoryEntityORM(Base):
    """Character, faction, location, or artifact pinned to its introduction unit."""

    __tablename__ = "story_entities"
    __table_args__ = (
        UniqueConstraint("title_id", "normalized_name", name="uq_story_entities_title_name"),
        Index("ix_story_entities_title_intro", "title_id", "introduced_at_unit_order"),
    )

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    title_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("media_titles.id", ondelete="CASCADE"),
        nullable=False,
    )
    canonical_name: Mapped[str] = mapped_column(String(128), nullable=False)
    normalized_name: Mapped[str] = mapped_column(String(128), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(32), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    image_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    introduced_at_unit_order: Mapped[int] = mapped_column(Integer, nullable=False)
    introduced_unit_label: Mapped[str] = mapped_column(String(32), nullable=False)


class EntityRelationORM(Base):
    """Directed relationship edge gated by revealed_at and optional valid_until bounds."""

    __tablename__ = "entity_relations"
    __table_args__ = (
        UniqueConstraint(
            "title_id",
            "source_entity_id",
            "target_entity_id",
            "relation_type",
            "revealed_at_unit_order",
            name="uq_entity_relations_fact",
        ),
        Index("ix_entity_relations_title_revealed", "title_id", "revealed_at_unit_order"),
    )

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    title_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("media_titles.id", ondelete="CASCADE"),
        nullable=False,
    )
    source_entity_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("story_entities.id", ondelete="CASCADE"),
        nullable=False,
    )
    target_entity_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("story_entities.id", ondelete="CASCADE"),
        nullable=False,
    )
    relation_type: Mapped[str] = mapped_column(String(64), nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    revealed_at_unit_order: Mapped[int] = mapped_column(Integer, nullable=False)
    revealed_unit_label: Mapped[str] = mapped_column(String(32), nullable=False)
    valid_until_unit_order: Mapped[int | None] = mapped_column(Integer, nullable=True)


class WatchRoomORM(Base):
    """Persistent spoiler-safe watch-club discussion room."""

    __tablename__ = "watch_rooms"
    __table_args__ = (
        UniqueConstraint("title_id", "slug", name="uq_watch_rooms_title_slug"),
    )

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    title_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("media_titles.id", ondelete="CASCADE"),
        nullable=False,
    )
    slug: Mapped[str] = mapped_column(String(128), nullable=False)
    name: Mapped[str] = mapped_column(String(256), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class WatchMessageORM(Base):
    """Persistent watch-club message tagged with the poster's spoiler_unit_order."""

    __tablename__ = "watch_messages"
    __table_args__ = (Index("ix_watch_messages_room_created", "room_id", "created_at"),)

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    room_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("watch_rooms.id", ondelete="CASCADE"),
        nullable=False,
    )
    title_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("media_titles.id", ondelete="CASCADE"),
        nullable=False,
    )
    author: Mapped[str] = mapped_column(String(128), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    spoiler_unit_order: Mapped[int] = mapped_column(Integer, nullable=False)
    spoiler_unit_label: Mapped[str] = mapped_column(String(32), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class SpoilerRevealAuditORM(Base):
    """Audit log recording explicit viewer spoiler-reveal toggles."""

    __tablename__ = "spoiler_reveal_audit"
    __table_args__ = (
        UniqueConstraint(
            "room_id",
            "message_id",
            "viewer_id",
            name="uq_spoiler_reveal_viewer_msg",
        ),
    )

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    room_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("watch_rooms.id", ondelete="CASCADE"),
        nullable=False,
    )
    message_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("watch_messages.id", ondelete="CASCADE"),
        nullable=False,
    )
    viewer_id: Mapped[str] = mapped_column(String(128), nullable=False)
    viewer_unit_order: Mapped[int] = mapped_column(Integer, nullable=False)
    message_unit_order: Mapped[int] = mapped_column(Integer, nullable=False)
    revealed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class StoryTriviaORM(Base):
    """Progress-gated trivia nugget, easter egg, or quiz pinned to revealed_at_unit_order."""

    __tablename__ = "story_trivia"
    __table_args__ = (
        UniqueConstraint("title_id", "prompt_hash", name="uq_story_trivia_title_prompt_hash"),
        Index("ix_story_trivia_title_revealed", "title_id", "revealed_at_unit_order"),
    )

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    title_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("media_titles.id", ondelete="CASCADE"),
        nullable=False,
    )
    category: Mapped[str] = mapped_column(String(32), nullable=False)
    prompt: Mapped[str] = mapped_column(Text, nullable=False)
    prompt_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    fact: Mapped[str] = mapped_column(Text, nullable=False)
    revealed_at_unit_order: Mapped[int] = mapped_column(Integer, nullable=False)
    revealed_unit_label: Mapped[str] = mapped_column(String(32), nullable=False)
    scene_ref: Mapped[str | None] = mapped_column(String(128), nullable=True)
    author: Mapped[str] = mapped_column(String(128), nullable=False, default="Spoiled Curated")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class TitleThemeProfileORM(Base):
    """Spoiler-free genre/mood metadata and pgvector theme embedding for title matching."""

    __tablename__ = "title_theme_profiles"
    __table_args__ = (
        Index(
            "ix_title_theme_profiles_embedding_hnsw",
            "theme_embedding",
            postgresql_using="hnsw",
            postgresql_ops={"theme_embedding": "vector_cosine_ops"},
        ),
    )

    title_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("media_titles.id", ondelete="CASCADE"),
        primary_key=True,
    )
    genres_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    mood_tags_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    spoiler_free_pitch: Mapped[str] = mapped_column(Text, nullable=False, default="")
    theme_embedding: Mapped[list[float] | None] = mapped_column(
        Vector(DEFAULT_EMBEDDING_DIMENSION),
        nullable=True,
    )
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
