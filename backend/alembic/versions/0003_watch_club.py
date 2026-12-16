"""Create watch_rooms, watch_messages, and spoiler_reveal_audit tables.

Revision ID: 0003_watch_club
Revises: 0002_character_graph
Create Date: 2026-12-15
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003_watch_club"
down_revision: str | Sequence[str] | None = "0002_character_graph"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create watch-club room, message, and audit reveal tables."""
    op.create_table(
        "watch_rooms",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("title_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("slug", sa.String(length=128), nullable=False),
        sa.Column("name", sa.String(length=256), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["title_id"], ["media_titles.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("title_id", "slug", name="uq_watch_rooms_title_slug"),
    )

    op.create_table(
        "watch_messages",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("room_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("title_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("author", sa.String(length=128), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("spoiler_unit_order", sa.Integer(), nullable=False),
        sa.Column("spoiler_unit_label", sa.String(length=32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["room_id"], ["watch_rooms.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["title_id"], ["media_titles.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_watch_messages_room_created",
        "watch_messages",
        ["room_id", "created_at"],
    )

    op.create_table(
        "spoiler_reveal_audit",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("room_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("message_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("viewer_id", sa.String(length=128), nullable=False),
        sa.Column("viewer_unit_order", sa.Integer(), nullable=False),
        sa.Column("message_unit_order", sa.Integer(), nullable=False),
        sa.Column("revealed_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["message_id"], ["watch_messages.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["room_id"], ["watch_rooms.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "room_id",
            "message_id",
            "viewer_id",
            name="uq_spoiler_reveal_viewer_msg",
        ),
    )


def downgrade() -> None:
    """Drop watch-club tables cleanly."""
    op.drop_table("spoiler_reveal_audit")
    op.drop_index("ix_watch_messages_room_created", table_name="watch_messages")
    op.drop_table("watch_messages")
    op.drop_table("watch_rooms")
