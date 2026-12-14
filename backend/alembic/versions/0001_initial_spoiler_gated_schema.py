"""Create media_titles, media_units, and spoiler-gated story_chunks tables.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-14
"""

from collections.abc import Sequence

import pgvector.sqlalchemy
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001_initial_schema"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Enable pgvector and create core tables with HNSW and GIN indexes."""
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    op.create_table(
        "media_titles",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("slug", sa.String(length=128), nullable=False),
        sa.Column("name", sa.String(length=256), nullable=False),
        sa.Column("media_type", sa.String(length=32), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("slug"),
    )

    op.create_table(
        "media_units",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("title_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("unit_order", sa.Integer(), nullable=False),
        sa.Column("label", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=256), nullable=False),
        sa.Column("season_number", sa.Integer(), nullable=True),
        sa.Column("episode_number", sa.Integer(), nullable=True),
        sa.Column("chapter_number", sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(["title_id"], ["media_titles.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("title_id", "unit_order", name="uq_media_units_title_order"),
    )
    op.create_index("ix_media_units_title_order", "media_units", ["title_id", "unit_order"])

    op.create_table(
        "story_chunks",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("title_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("unit_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("unit_order", sa.Integer(), nullable=False),
        sa.Column("unit_label", sa.String(length=32), nullable=False),
        sa.Column("chunk_index", sa.Integer(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("source_type", sa.String(length=32), nullable=False),
        sa.Column("scene_ref", sa.String(length=128), nullable=True),
        sa.Column("embedding", pgvector.sqlalchemy.Vector(dim=384), nullable=True),
        sa.Column(
            "search_vector",
            postgresql.TSVECTOR(),
            sa.Computed("to_tsvector('english', coalesce(content, ''))", persisted=True),
            nullable=True,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["title_id"], ["media_titles.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["unit_id"], ["media_units.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("unit_id", "content_hash", name="uq_story_chunks_unit_hash"),
    )
    op.create_index(
        "ix_story_chunks_title_unit_order",
        "story_chunks",
        ["title_id", "unit_order"],
    )
    op.create_index(
        "ix_story_chunks_search_vector",
        "story_chunks",
        ["search_vector"],
        postgresql_using="gin",
    )
    op.create_index(
        "ix_story_chunks_embedding_hnsw",
        "story_chunks",
        ["embedding"],
        postgresql_using="hnsw",
        postgresql_ops={"embedding": "vector_cosine_ops"},
    )


def downgrade() -> None:
    """Drop core tables cleanly."""
    op.drop_index("ix_story_chunks_embedding_hnsw", table_name="story_chunks")
    op.drop_index("ix_story_chunks_search_vector", table_name="story_chunks")
    op.drop_index("ix_story_chunks_title_unit_order", table_name="story_chunks")
    op.drop_table("story_chunks")
    op.drop_index("ix_media_units_title_order", table_name="media_units")
    op.drop_table("media_units")
    op.drop_table("media_titles")
