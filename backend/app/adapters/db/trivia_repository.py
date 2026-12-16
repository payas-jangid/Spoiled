"""PostgreSQL adapter implementing progress-gated TriviaRepository."""

import hashlib
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.adapters.db.models import StoryTriviaORM
from app.domain.errors import InvalidProgressError
from app.domain.models import StoryTrivia, TriviaCategory


def _prompt_hash(unit_order: int, prompt: str) -> str:
    normalized = " ".join(prompt.lower().split())
    return hashlib.sha256(f"{unit_order}:{normalized}".encode()).hexdigest()


def _to_domain_trivia(row: StoryTriviaORM) -> StoryTrivia:
    return StoryTrivia(
        id=row.id,
        title_id=row.title_id,
        category=TriviaCategory(row.category),
        prompt=row.prompt,
        fact=row.fact,
        revealed_at_unit_order=row.revealed_at_unit_order,
        revealed_unit_label=row.revealed_unit_label,
        scene_ref=row.scene_ref,
        author=row.author,
        created_at=row.created_at,
    )


class PostgresTriviaRepository:
    """PostgreSQL implementation of TriviaRepository with strict SQL boundary filtering."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def upsert_trivia(self, trivia: StoryTrivia) -> StoryTrivia:
        stmt = (
            pg_insert(StoryTriviaORM)
            .values(
                id=trivia.id,
                title_id=trivia.title_id,
                category=str(trivia.category),
                prompt=trivia.prompt.strip(),
                prompt_hash=_prompt_hash(trivia.revealed_at_unit_order, trivia.prompt),
                fact=trivia.fact.strip(),
                revealed_at_unit_order=trivia.revealed_at_unit_order,
                revealed_unit_label=trivia.revealed_unit_label,
                scene_ref=trivia.scene_ref,
                author=trivia.author.strip() or "Spoiled Curated",
                created_at=trivia.created_at,
            )
            .on_conflict_do_update(
                constraint="uq_story_trivia_title_prompt_hash",
                set_={
                    "category": str(trivia.category),
                    "fact": trivia.fact.strip(),
                    "revealed_unit_label": trivia.revealed_unit_label,
                    "scene_ref": trivia.scene_ref,
                },
            )
            .returning(StoryTriviaORM)
        )
        async with self._session_factory() as session:
            row = (await session.execute(stmt)).scalar_one()
            await session.commit()
            return _to_domain_trivia(row)

    async def list_visible_trivia(
        self,
        title_id: UUID,
        max_unit_order: int,
    ) -> list[StoryTrivia]:
        if max_unit_order < 1:
            raise InvalidProgressError("max_unit_order must be >= 1")
        stmt = (
            select(StoryTriviaORM)
            .where(
                StoryTriviaORM.title_id == title_id,
                StoryTriviaORM.revealed_at_unit_order <= max_unit_order,
            )
            .order_by(
                StoryTriviaORM.revealed_at_unit_order.desc(),
                StoryTriviaORM.created_at.desc(),
            )
        )
        async with self._session_factory() as session:
            rows = (await session.execute(stmt)).scalars().all()
            return [_to_domain_trivia(row) for row in rows]

    async def count_locked_trivia(self, title_id: UUID, max_unit_order: int) -> int:
        if max_unit_order < 1:
            raise InvalidProgressError("max_unit_order must be >= 1")
        stmt = select(func.count(StoryTriviaORM.id)).where(
            StoryTriviaORM.title_id == title_id,
            StoryTriviaORM.revealed_at_unit_order > max_unit_order,
        )
        async with self._session_factory() as session:
            count = (await session.execute(stmt)).scalar_one()
            return int(count or 0)
