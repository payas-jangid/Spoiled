"""Create story_trivia and title_theme_profiles tables with pgvector HNSW index.

Revision ID: 0004_trivia_and_recommendations
Revises: 0003_watch_club
Create Date: 2026-12-16
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects import postgresql

revision: str = "0004_trivia_and_recommendations"
down_revision: str | Sequence[str] | None = "0003_watch_club"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create progress-gated trivia and title theme similarity tables."""
    op.create_table(
        "story_trivia",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("title_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("category", sa.String(length=32), nullable=False),
        sa.Column("prompt", sa.Text(), nullable=False),
        sa.Column("prompt_hash", sa.String(length=64), nullable=False),
        sa.Column("fact", sa.Text(), nullable=False),
        sa.Column("revealed_at_unit_order", sa.Integer(), nullable=False),
        sa.Column("revealed_unit_label", sa.String(length=32), nullable=False),
        sa.Column("scene_ref", sa.String(length=128), nullable=True),
        sa.Column("author", sa.String(length=128), nullable=False, default="Spoiled Curated"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["title_id"], ["media_titles.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("title_id", "prompt_hash", name="uq_story_trivia_title_prompt_hash"),
    )
    op.create_index(
        "ix_story_trivia_title_revealed",
        "story_trivia",
        ["title_id", "revealed_at_unit_order"],
    )

    op.create_table(
        "title_theme_profiles",
        sa.Column("title_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("genres_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("mood_tags_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("spoiler_free_pitch", sa.Text(), nullable=False, server_default=""),
        sa.Column("theme_embedding", Vector(384), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["title_id"], ["media_titles.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("title_id"),
    )
    op.create_index(
        "ix_title_theme_profiles_embedding_hnsw",
        "title_theme_profiles",
        ["theme_embedding"],
        postgresql_using="hnsw",
        postgresql_ops={"theme_embedding": "vector_cosine_ops"},
    )


def downgrade() -> None:
    """Drop trivia and theme similarity tables."""
    op.drop_index("ix_title_theme_profiles_embedding_hnsw", table_name="title_theme_profiles")
    op.drop_table("title_theme_profiles")
    op.drop_index("ix_story_trivia_title_revealed", table_name="story_trivia")
    op.drop_table("story_trivia")
