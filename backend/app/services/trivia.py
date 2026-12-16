"""Application service for spoiler-safe progress-gated Trivia & Easter Eggs."""

from app.domain.errors import NotFoundError
from app.domain.models import (
    MediaTitle,
    ProgressCursor,
    StoryTrivia,
    TriviaCategory,
    TriviaFeed,
)
from app.domain.ports import TitleRepository, TriviaRepository


class TriviaService:
    """Provides progress-gated story trivia and mini-quiz facts."""

    def __init__(
        self,
        title_repo: TitleRepository,
        trivia_repo: TriviaRepository,
    ) -> None:
        self._title_repo = title_repo
        self._trivia_repo = trivia_repo

    async def list_trivia(
        self,
        title_slug: str,
        cursor: ProgressCursor,
        resolved_title: MediaTitle | None = None,
    ) -> TriviaFeed:
        """Return only trivia revealed at or before cursor plus count of locked future trivia."""
        title = resolved_title or await self._title_repo.get_title_by_slug(title_slug)
        if title is None:
            raise NotFoundError(f"Title '{title_slug}' not found")

        visible = await self._trivia_repo.list_visible_trivia(title.id, cursor.unit_order)
        # Defense in depth: verify domain invariant on every returned trivia record.
        safe_items = tuple(
            item for item in visible if cursor.allows(item.revealed_at_unit_order)
        )
        locked_count = await self._trivia_repo.count_locked_trivia(title.id, cursor.unit_order)
        return TriviaFeed(
            title_slug=title.slug,
            cursor_label=cursor.label,
            cursor_unit_order=cursor.unit_order,
            items=safe_items,
            locked_count=locked_count,
        )

    async def add_trivia(
        self,
        title_slug: str,
        cursor: ProgressCursor,
        category: TriviaCategory,
        prompt: str,
        fact: str,
        scene_ref: str | None = None,
        author: str = "Spoiled Community",
    ) -> StoryTrivia:
        """Persist a new trivia card strictly tagged to its spoiler boundary."""
        title = await self._title_repo.get_title_by_slug(title_slug)
        if title is None:
            raise NotFoundError(f"Title '{title_slug}' not found")

        item = StoryTrivia(
            title_id=title.id,
            category=category,
            prompt=prompt.strip(),
            fact=fact.strip(),
            revealed_at_unit_order=cursor.unit_order,
            revealed_unit_label=cursor.label,
            scene_ref=scene_ref.strip() if scene_ref else None,
            author=author.strip() or "Spoiled Community",
        )
        return await self._trivia_repo.upsert_trivia(item)
