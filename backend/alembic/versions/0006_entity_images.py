"""Add nullable image_url column to story_entities for character portraits.

Revision ID: 0006_entity_images
Revises: 0005_title_posters
Create Date: 2026-12-19
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006_entity_images"
down_revision: str | Sequence[str] | None = "0005_title_posters"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add image_url column to story_entities."""
    op.add_column(
        "story_entities",
        sa.Column("image_url", sa.String(length=512), nullable=True),
    )


def downgrade() -> None:
    """Drop image_url column from story_entities."""
    op.drop_column("story_entities", "image_url")
