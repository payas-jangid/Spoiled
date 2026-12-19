"""Add nullable poster_url column to media_titles for title cover art.

Revision ID: 0005_title_posters
Revises: 0004_trivia_and_recommendations
Create Date: 2026-12-19
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005_title_posters"
down_revision: str | Sequence[str] | None = "0004_trivia_and_recommendations"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add poster_url column to media_titles."""
    op.add_column(
        "media_titles",
        sa.Column("poster_url", sa.String(length=512), nullable=True),
    )


def downgrade() -> None:
    """Drop poster_url column from media_titles."""
    op.drop_column("media_titles", "poster_url")
