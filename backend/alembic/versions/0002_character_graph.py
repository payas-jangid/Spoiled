"""Create story_entities and entity_relations tables for progress-gated graphs.

Revision ID: 0002_character_graph
Revises: 0001_initial_schema
Create Date: 2026-12-15
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002_character_graph"
down_revision: str | Sequence[str] | None = "0001_initial_schema"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create story_entities and entity_relations with progress indexes."""
    op.create_table(
        "story_entities",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("title_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("canonical_name", sa.String(length=128), nullable=False),
        sa.Column("normalized_name", sa.String(length=128), nullable=False),
        sa.Column("entity_type", sa.String(length=32), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("introduced_at_unit_order", sa.Integer(), nullable=False),
        sa.Column("introduced_unit_label", sa.String(length=32), nullable=False),
        sa.ForeignKeyConstraint(["title_id"], ["media_titles.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("title_id", "normalized_name", name="uq_story_entities_title_name"),
    )
    op.create_index(
        "ix_story_entities_title_intro",
        "story_entities",
        ["title_id", "introduced_at_unit_order"],
    )

    op.create_table(
        "entity_relations",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("title_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("source_entity_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("target_entity_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("relation_type", sa.String(length=64), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("revealed_at_unit_order", sa.Integer(), nullable=False),
        sa.Column("revealed_unit_label", sa.String(length=32), nullable=False),
        sa.Column("valid_until_unit_order", sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(["title_id"], ["media_titles.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["source_entity_id"], ["story_entities.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["target_entity_id"], ["story_entities.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "title_id",
            "source_entity_id",
            "target_entity_id",
            "relation_type",
            "revealed_at_unit_order",
            name="uq_entity_relations_fact",
        ),
    )
    op.create_index(
        "ix_entity_relations_title_revealed",
        "entity_relations",
        ["title_id", "revealed_at_unit_order"],
    )


def downgrade() -> None:
    """Drop character graph tables cleanly."""
    op.drop_index("ix_entity_relations_title_revealed", table_name="entity_relations")
    op.drop_table("entity_relations")
    op.drop_index("ix_story_entities_title_intro", table_name="story_entities")
    op.drop_table("story_entities")
