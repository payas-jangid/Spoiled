"""PostgreSQL adapter implementing TitleSimilarityRepository via pgvector."""

import json
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.adapters.db.models import MediaTitleORM, TitleThemeProfileORM
from app.domain.models import MediaTitle, MediaType, TitleThemeProfile


def _to_domain_title(row: MediaTitleORM) -> MediaTitle:
    return MediaTitle(
        id=row.id,
        slug=row.slug,
        name=row.name,
        media_type=MediaType(row.media_type),
        description=row.description,
        created_at=row.created_at,
        poster_url=row.poster_url,
    )


def _to_domain_profile(row: TitleThemeProfileORM) -> TitleThemeProfile:
    genres = tuple(json.loads(row.genres_json or "[]"))
    mood_tags = tuple(json.loads(row.mood_tags_json or "[]"))
    emb = tuple(float(x) for x in row.theme_embedding) if row.theme_embedding is not None else None
    return TitleThemeProfile(
        title_id=row.title_id,
        genres=genres,
        mood_tags=mood_tags,
        spoiler_free_pitch=row.spoiler_free_pitch,
        theme_embedding=emb,
        updated_at=row.updated_at,
    )


class PostgresTitleSimilarityRepository:
    """PostgreSQL + pgvector cosine distance similarity repository."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def upsert_theme_profile(self, profile: TitleThemeProfile) -> TitleThemeProfile:
        stmt = (
            pg_insert(TitleThemeProfileORM)
            .values(
                title_id=profile.title_id,
                genres_json=json.dumps(list(profile.genres)),
                mood_tags_json=json.dumps(list(profile.mood_tags)),
                spoiler_free_pitch=profile.spoiler_free_pitch,
                theme_embedding=(
                    list(profile.theme_embedding)
                    if profile.theme_embedding is not None
                    else None
                ),
                updated_at=profile.updated_at,
            )
            .on_conflict_do_update(
                index_elements=[TitleThemeProfileORM.title_id],
                set_={
                    "genres_json": json.dumps(list(profile.genres)),
                    "mood_tags_json": json.dumps(list(profile.mood_tags)),
                    "spoiler_free_pitch": profile.spoiler_free_pitch,
                    "theme_embedding": (
                        list(profile.theme_embedding)
                        if profile.theme_embedding is not None
                        else None
                    ),
                    "updated_at": profile.updated_at,
                },
            )
            .returning(TitleThemeProfileORM)
        )
        async with self._session_factory() as session:
            row = (await session.execute(stmt)).scalar_one()
            await session.commit()
            return _to_domain_profile(row)

    async def get_theme_profile(self, title_id: UUID) -> TitleThemeProfile | None:
        stmt = select(TitleThemeProfileORM).where(TitleThemeProfileORM.title_id == title_id)
        async with self._session_factory() as session:
            row = (await session.execute(stmt)).scalar_one_or_none()
            return _to_domain_profile(row) if row is not None else None

    async def find_similar_titles(
        self,
        title_id: UUID,
        limit: int = 6,
    ) -> list[tuple[MediaTitle, TitleThemeProfile, float]]:
        target = await self.get_theme_profile(title_id)
        if target is None or target.theme_embedding is None:
            return []

        distance = TitleThemeProfileORM.theme_embedding.cosine_distance(
            list(target.theme_embedding)
        )
        stmt = (
            select(MediaTitleORM, TitleThemeProfileORM, distance.label("distance"))
            .join(TitleThemeProfileORM, TitleThemeProfileORM.title_id == MediaTitleORM.id)
            .where(
                MediaTitleORM.id != title_id,
                TitleThemeProfileORM.theme_embedding.is_not(None),
            )
            .order_by(distance.asc(), MediaTitleORM.name.asc())
            .limit(limit)
        )
        async with self._session_factory() as session:
            rows = (await session.execute(stmt)).all()

        return [
            (
                _to_domain_title(title_row),
                _to_domain_profile(profile_row),
                max(0.0, 1.0 - float(dist)),
            )
            for title_row, profile_row, dist in rows
        ]
