"""Integration tests for Postgres repositories with pgvector and tsvector spoiler gating."""

from collections.abc import AsyncIterator
from uuid import uuid4

import pytest
from sqlalchemy import delete

from app.adapters.db.models import MediaTitleORM
from app.adapters.db.repositories import PostgresChunkRepository, PostgresTitleRepository
from app.adapters.db.session import build_engine, build_session_factory
from app.config import get_settings
from app.domain.models import (
    MediaTitle,
    MediaType,
    MediaUnit,
    ProgressCursor,
    StoryChunk,
    compute_content_hash,
)


def _unit_vector(dim_index: int, total_dims: int = 384) -> tuple[float, ...]:
    vec = [0.0] * total_dims
    vec[dim_index] = 1.0
    return tuple(vec)


@pytest.fixture
async def db_repos() -> AsyncIterator[tuple[PostgresTitleRepository, PostgresChunkRepository]]:
    settings = get_settings()
    engine = build_engine(settings.database_url)
    session_factory = build_session_factory(engine)
    yield PostgresTitleRepository(session_factory), PostgresChunkRepository(session_factory)
    await engine.dispose()


async def test_title_and_unit_upsert_ordering(
    db_repos: tuple[PostgresTitleRepository, PostgresChunkRepository],
) -> None:
    title_repo, _ = db_repos
    slug = f"test-series-{uuid4().hex[:8]}"
    created = await title_repo.upsert_title(
        MediaTitle(slug=slug, name="Chrono Mystery", media_type=MediaType.TV_SHOW)
    )

    try:
        s2e1 = ProgressCursor.from_episode(2, 1)
        s1e1 = ProgressCursor.from_episode(1, 1)
        await title_repo.upsert_unit(
            MediaUnit(
                title_id=created.id,
                unit_order=s2e1.unit_order,
                label=s2e1.label,
                name="Aftermath",
                season_number=2,
                episode_number=1,
            )
        )
        await title_repo.upsert_unit(
            MediaUnit(
                title_id=created.id,
                unit_order=s1e1.unit_order,
                label=s1e1.label,
                name="Pilot",
                season_number=1,
                episode_number=1,
            )
        )

        units = await title_repo.list_units(created.id)
        assert [u.label for u in units] == ["S01E01", "S02E01"]
    finally:
        engine = build_engine(get_settings().database_url)
        session_factory = build_session_factory(engine)
        async with session_factory() as session:
            await session.execute(delete(MediaTitleORM).where(MediaTitleORM.id == created.id))
            await session.commit()
        await engine.dispose()


async def test_dense_and_sparse_search_never_leak_future_spoilers(
    db_repos: tuple[PostgresTitleRepository, PostgresChunkRepository],
) -> None:
    title_repo, chunk_repo = db_repos
    slug = f"spoiler-gate-{uuid4().hex[:8]}"
    title = await title_repo.upsert_title(
        MediaTitle(slug=slug, name="Winden Secrets", media_type=MediaType.TV_SHOW)
    )

    try:
        ep1_cursor = ProgressCursor.from_episode(1, 1)
        ep3_cursor = ProgressCursor.from_episode(1, 3)
        s2_cursor = ProgressCursor.from_episode(2, 1)

        u1 = await title_repo.upsert_unit(
            MediaUnit(
                title_id=title.id,
                unit_order=ep1_cursor.unit_order,
                label=ep1_cursor.label,
                season_number=1,
                episode_number=1,
            )
        )
        u3 = await title_repo.upsert_unit(
            MediaUnit(
                title_id=title.id,
                unit_order=ep3_cursor.unit_order,
                label=ep3_cursor.label,
                season_number=1,
                episode_number=3,
            )
        )
        u_future = await title_repo.upsert_unit(
            MediaUnit(
                title_id=title.id,
                unit_order=s2_cursor.unit_order,
                label=s2_cursor.label,
                season_number=2,
                episode_number=1,
            )
        )

        # Notice the future episode has an exact-match embedding (dim 0 = 1.0)
        # and explicit keywords ("betrayal mastermind clockmaker"), yet must stay hidden at S01E03.
        chunks = [
            StoryChunk(
                title_id=title.id,
                unit_id=u1.id,
                unit_order=u1.unit_order,
                unit_label=u1.label,
                chunk_index=0,
                content="Jonas meets the friendly clockmaker in Winden.",
                content_hash=compute_content_hash(
                    title.id, u1.unit_order, "Jonas meets the friendly clockmaker in Winden."
                ),
                embedding=_unit_vector(1),
            ),
            StoryChunk(
                title_id=title.id,
                unit_id=u3.id,
                unit_order=u3.unit_order,
                unit_label=u3.label,
                chunk_index=0,
                content="The clockmaker gives Jonas a broken brass watch.",
                content_hash=compute_content_hash(
                    title.id, u3.unit_order, "The clockmaker gives Jonas a broken brass watch."
                ),
                embedding=_unit_vector(2),
            ),
            StoryChunk(
                title_id=title.id,
                unit_id=u_future.id,
                unit_order=u_future.unit_order,
                unit_label=u_future.label,
                chunk_index=0,
                content="Spoiler: the clockmaker is secretly the mastermind behind the betrayal.",
                content_hash=compute_content_hash(
                    title.id,
                    u_future.unit_order,
                    "Spoiler: the clockmaker is secretly the mastermind behind the betrayal.",
                ),
                embedding=_unit_vector(0),
            ),
        ]

        affected = await chunk_repo.upsert_chunks(chunks)
        assert affected == 3
        hashes = await chunk_repo.get_existing_hashes(title.id, u1.id)
        assert chunks[0].content_hash in hashes

        # At S01E03, dense query matching S02E01's exact vector MUST NOT return S02E01.
        dense_early = await chunk_repo.search_dense(
            title_id=title.id,
            query_embedding=_unit_vector(0),
            max_unit_order=ep3_cursor.unit_order,
            limit=10,
        )
        assert all(item.chunk.unit_order <= ep3_cursor.unit_order for item in dense_early)
        assert all(item.chunk.unit_label != "S02E01" for item in dense_early)

        # At S01E03, sparse query for "mastermind betrayal" MUST return nothing.
        sparse_early = await chunk_repo.search_sparse(
            title_id=title.id,
            query_text="mastermind betrayal",
            max_unit_order=ep3_cursor.unit_order,
            limit=10,
        )
        assert sparse_early == []

        # Once user reaches S02E01, both dense and sparse queries unlock the reveal.
        dense_unlocked = await chunk_repo.search_dense(
            title_id=title.id,
            query_embedding=_unit_vector(0),
            max_unit_order=s2_cursor.unit_order,
            limit=10,
        )
        assert dense_unlocked[0].chunk.unit_label == "S02E01"

        sparse_unlocked = await chunk_repo.search_sparse(
            title_id=title.id,
            query_text="mastermind betrayal",
            max_unit_order=s2_cursor.unit_order,
            limit=10,
        )
        assert len(sparse_unlocked) == 1
        assert sparse_unlocked[0].chunk.unit_label == "S02E01"
    finally:
        engine = build_engine(get_settings().database_url)
        session_factory = build_session_factory(engine)
        async with session_factory() as session:
            await session.execute(delete(MediaTitleORM).where(MediaTitleORM.id == title.id))
            await session.commit()
        await engine.dispose()


async def test_upsert_title_persists_and_preserves_poster_url(
    db_repos: tuple[PostgresTitleRepository, PostgresChunkRepository],
) -> None:
    title_repo, _ = db_repos
    slug = f"poster-series-{uuid4().hex[:8]}"
    created = await title_repo.upsert_title(
        MediaTitle(
            slug=slug,
            name="Poster Test Show",
            media_type=MediaType.TV_SHOW,
            poster_url="/posters/clockwork-paradox.svg",
        )
    )
    assert created.poster_url == "/posters/clockwork-paradox.svg"

    try:
        preserved = await title_repo.upsert_title(
            MediaTitle(
                slug=slug,
                name="Poster Test Show",
                media_type=MediaType.TV_SHOW,
                poster_url=None,
            )
        )
        assert preserved.poster_url == "/posters/clockwork-paradox.svg"

        updated = await title_repo.upsert_title(
            MediaTitle(
                slug=slug,
                name="Poster Test Show",
                media_type=MediaType.TV_SHOW,
                poster_url="https://image.tmdb.org/t/p/w342/new.jpg",
            )
        )
        assert updated.poster_url == "https://image.tmdb.org/t/p/w342/new.jpg"
    finally:
        engine = build_engine(get_settings().database_url)
        session_factory = build_session_factory(engine)
        async with session_factory() as session:
            await session.execute(delete(MediaTitleORM).where(MediaTitleORM.id == created.id))
            await session.commit()
        await engine.dispose()
