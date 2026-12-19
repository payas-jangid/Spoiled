"""PostgreSQL repository implementations for titles, units, and story chunks."""

import re
from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.adapters.db.models import MediaTitleORM, MediaUnitORM, StoryChunkORM
from app.domain.errors import InvalidProgressError
from app.domain.models import MediaTitle, MediaType, MediaUnit, RetrievedChunk, StoryChunk

_FTS_TOKEN_RE = re.compile(r"[a-zA-Z0-9]+")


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


def _to_domain_unit(row: MediaUnitORM) -> MediaUnit:
    return MediaUnit(
        id=row.id,
        title_id=row.title_id,
        unit_order=row.unit_order,
        label=row.label,
        name=row.name,
        season_number=row.season_number,
        episode_number=row.episode_number,
        chapter_number=row.chapter_number,
    )


def _to_domain_chunk(row: StoryChunkORM) -> StoryChunk:
    embedding = (
        tuple(float(val) for val in row.embedding) if row.embedding is not None else None
    )
    return StoryChunk(
        id=row.id,
        title_id=row.title_id,
        unit_id=row.unit_id,
        unit_order=row.unit_order,
        unit_label=row.unit_label,
        chunk_index=row.chunk_index,
        content=row.content,
        content_hash=row.content_hash,
        source_type=row.source_type,
        scene_ref=row.scene_ref,
        embedding=embedding,
        created_at=row.created_at,
    )


class PostgresTitleRepository:
    """PostgreSQL adapter implementing TitleRepository."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def upsert_title(self, title: MediaTitle) -> MediaTitle:
        insert_stmt = pg_insert(MediaTitleORM).values(
            id=title.id,
            slug=title.slug,
            name=title.name,
            media_type=str(title.media_type),
            description=title.description,
            poster_url=title.poster_url,
            created_at=title.created_at,
        )
        stmt = insert_stmt.on_conflict_do_update(
            index_elements=["slug"],
            set_={
                "name": title.name,
                "media_type": str(title.media_type),
                "description": title.description,
                "poster_url": func.coalesce(
                    insert_stmt.excluded.poster_url,
                    MediaTitleORM.poster_url,
                ),
            },
        ).returning(MediaTitleORM)
        async with self._session_factory() as session:
            row = (await session.execute(stmt)).scalar_one()
            await session.commit()
            return _to_domain_title(row)

    async def get_title_by_id(self, title_id: UUID) -> MediaTitle | None:
        async with self._session_factory() as session:
            row = await session.get(MediaTitleORM, title_id)
            return _to_domain_title(row) if row is not None else None

    async def get_title_by_slug(self, slug: str) -> MediaTitle | None:
        stmt = select(MediaTitleORM).where(MediaTitleORM.slug == slug)
        async with self._session_factory() as session:
            row = (await session.execute(stmt)).scalar_one_or_none()
            return _to_domain_title(row) if row is not None else None

    async def list_titles(self) -> list[MediaTitle]:
        stmt = select(MediaTitleORM).order_by(MediaTitleORM.name.asc())
        async with self._session_factory() as session:
            rows = (await session.execute(stmt)).scalars().all()
            return [_to_domain_title(row) for row in rows]

    async def upsert_unit(self, unit: MediaUnit) -> MediaUnit:
        stmt = (
            pg_insert(MediaUnitORM)
            .values(
                id=unit.id,
                title_id=unit.title_id,
                unit_order=unit.unit_order,
                label=unit.label,
                name=unit.name,
                season_number=unit.season_number,
                episode_number=unit.episode_number,
                chapter_number=unit.chapter_number,
            )
            .on_conflict_do_update(
                constraint="uq_media_units_title_order",
                set_={
                    "label": unit.label,
                    "name": unit.name,
                    "season_number": unit.season_number,
                    "episode_number": unit.episode_number,
                    "chapter_number": unit.chapter_number,
                },
            )
            .returning(MediaUnitORM)
        )
        async with self._session_factory() as session:
            row = (await session.execute(stmt)).scalar_one()
            await session.commit()
            return _to_domain_unit(row)

    async def list_units(self, title_id: UUID) -> list[MediaUnit]:
        stmt = (
            select(MediaUnitORM)
            .where(MediaUnitORM.title_id == title_id)
            .order_by(MediaUnitORM.unit_order.asc())
        )
        async with self._session_factory() as session:
            rows = (await session.execute(stmt)).scalars().all()
            return [_to_domain_unit(row) for row in rows]


class PostgresChunkRepository:
    """PostgreSQL + pgvector + tsvector adapter implementing ChunkRepository."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def upsert_chunks(self, chunks: Sequence[StoryChunk]) -> int:
        if not chunks:
            return 0

        values = [
            {
                "id": chunk.id,
                "title_id": chunk.title_id,
                "unit_id": chunk.unit_id,
                "unit_order": chunk.unit_order,
                "unit_label": chunk.unit_label,
                "chunk_index": chunk.chunk_index,
                "content": chunk.content,
                "content_hash": chunk.content_hash,
                "source_type": chunk.source_type,
                "scene_ref": chunk.scene_ref,
                "embedding": list(chunk.embedding) if chunk.embedding is not None else None,
                "created_at": chunk.created_at,
            }
            for chunk in chunks
        ]
        stmt = pg_insert(StoryChunkORM).values(values)
        stmt = stmt.on_conflict_do_update(
            constraint="uq_story_chunks_unit_hash",
            set_={
                "chunk_index": stmt.excluded.chunk_index,
                "unit_label": stmt.excluded.unit_label,
                "source_type": stmt.excluded.source_type,
                "scene_ref": stmt.excluded.scene_ref,
                "embedding": stmt.excluded.embedding,
            },
        )
        async with self._session_factory() as session:
            result = await session.execute(stmt)
            await session.commit()
            return int(result.rowcount or 0)

    async def get_existing_hashes(self, title_id: UUID, unit_id: UUID) -> set[str]:
        stmt = select(StoryChunkORM.content_hash).where(
            StoryChunkORM.title_id == title_id,
            StoryChunkORM.unit_id == unit_id,
        )
        async with self._session_factory() as session:
            rows = (await session.execute(stmt)).scalars().all()
            return set(rows)

    async def delete_unit_chunks(self, unit_id: UUID) -> int:
        stmt = delete(StoryChunkORM).where(StoryChunkORM.unit_id == unit_id)
        async with self._session_factory() as session:
            result = await session.execute(stmt)
            await session.commit()
            return int(result.rowcount or 0)

    async def search_dense(
        self,
        title_id: UUID,
        query_embedding: Sequence[float],
        max_unit_order: int,
        limit: int = 20,
    ) -> list[RetrievedChunk]:
        if max_unit_order < 1:
            raise InvalidProgressError("max_unit_order must be >= 1")

        distance = StoryChunkORM.embedding.cosine_distance(list(query_embedding))
        stmt = (
            select(StoryChunkORM, distance.label("distance"))
            .where(
                StoryChunkORM.title_id == title_id,
                StoryChunkORM.unit_order <= max_unit_order,
                StoryChunkORM.embedding.is_not(None),
            )
            .order_by(
                distance.asc(),
                StoryChunkORM.unit_order.asc(),
                StoryChunkORM.chunk_index.asc(),
            )
            .limit(limit)
        )
        async with self._session_factory() as session:
            rows = (await session.execute(stmt)).all()

        return [
            RetrievedChunk(
                chunk=_to_domain_chunk(row),
                dense_rank=rank,
                score=max(0.0, 1.0 - float(dist)),
            )
            for rank, (row, dist) in enumerate(rows, start=1)
        ]

    async def search_sparse(
        self,
        title_id: UUID,
        query_text: str,
        max_unit_order: int,
        limit: int = 20,
    ) -> list[RetrievedChunk]:
        if max_unit_order < 1:
            raise InvalidProgressError("max_unit_order must be >= 1")
        if not query_text.strip():
            return []

        tokens = _FTS_TOKEN_RE.findall(query_text)[:24]
        if not tokens:
            return []

        or_query = " OR ".join(tokens)
        ts_query = func.websearch_to_tsquery("english", or_query)
        rank_expr = func.ts_rank(StoryChunkORM.search_vector, ts_query)
        stmt = (
            select(StoryChunkORM, rank_expr.label("ts_rank"))
            .where(
                StoryChunkORM.title_id == title_id,
                StoryChunkORM.unit_order <= max_unit_order,
                StoryChunkORM.search_vector.op("@@")(ts_query),
            )
            .order_by(
                rank_expr.desc(),
                StoryChunkORM.unit_order.asc(),
                StoryChunkORM.chunk_index.asc(),
            )
            .limit(limit)
        )
        async with self._session_factory() as session:
            rows = (await session.execute(stmt)).all()

        return [
            RetrievedChunk(
                chunk=_to_domain_chunk(row),
                sparse_rank=rank,
                score=float(ts_rank),
            )
            for rank, (row, ts_rank) in enumerate(rows, start=1)
        ]
