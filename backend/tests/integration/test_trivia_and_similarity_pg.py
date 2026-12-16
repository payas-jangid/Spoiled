"""PostgreSQL integration tests for progress-gated Trivia and pgvector Title Similarity."""

from uuid import uuid4

from sqlalchemy import delete

from app.adapters.db.models import MediaTitleORM
from app.adapters.db.repositories import PostgresTitleRepository
from app.adapters.db.session import build_engine, build_session_factory
from app.adapters.db.similarity_repository import PostgresTitleSimilarityRepository
from app.adapters.db.trivia_repository import PostgresTriviaRepository
from app.adapters.embeddings.mock import DeterministicFeatureHashEmbedder
from app.adapters.metadata.mock import MockExternalMediaCatalog
from app.config import get_settings
from app.domain.models import (
    MediaTitle,
    MediaType,
    ProgressCursor,
    TriviaCategory,
)
from app.services.recommendations import RecommendationService
from app.services.trivia import TriviaService


async def test_postgres_trivia_gating_and_pgvector_similar_titles() -> None:
    settings = get_settings()
    engine = build_engine(settings.database_url)
    session_factory = build_session_factory(engine)
    title_repo = PostgresTitleRepository(session_factory)
    trivia_repo = PostgresTriviaRepository(session_factory)
    sim_repo = PostgresTitleSimilarityRepository(session_factory)

    suffix = uuid4().hex[:8]
    slug_a = f"it-movie-a-{suffix}"
    slug_b = f"it-movie-b-{suffix}"
    created_ids = []

    try:
        movie_a = await title_repo.upsert_title(
            MediaTitle(
                slug=slug_a,
                name=f"Alpine Signal {suffix}",
                media_type=MediaType.MOVIE,
                description="Snowbound acoustic time loop mystery inside a mountain dome.",
            )
        )
        movie_b = await title_repo.upsert_title(
            MediaTitle(
                slug=slug_b,
                name=f"Harbor Meridian {suffix}",
                media_type=MediaType.TV_SHOW,
                description="Coastal time loop mystery where every harbor clock stopped.",
            )
        )
        created_ids.extend([movie_a.id, movie_b.id])

        trivia_svc = TriviaService(title_repo=title_repo, trivia_repo=trivia_repo)
        await trivia_svc.add_trivia(
            slug_a,
            ProgressCursor.from_timestamp(15),
            TriviaCategory.PRODUCTION,
            "Dome sound foley",
            "Recorded with a cello bow on frozen steel.",
        )
        await trivia_svc.add_trivia(
            slug_a,
            ProgressCursor.from_timestamp(75),
            TriviaCategory.QUIZ,
            "Ending secret",
            "Signal originated from 1998 archive vault.",
        )

        early = await trivia_svc.list_trivia(slug_a, ProgressCursor.from_timestamp(15))
        assert [item.prompt for item in early.items] == ["Dome sound foley"]
        assert early.locked_count == 1

        rec_svc = RecommendationService(
            title_repo=title_repo,
            similarity_repo=sim_repo,
            embedder=DeterministicFeatureHashEmbedder(),
            external_catalog=MockExternalMediaCatalog(),
        )
        await rec_svc.upsert_theme_profile(
            movie_a,
            genres=("Sci-Fi", "Mystery"),
            mood_tags=("time-loop", "atmospheric"),
            spoiler_free_pitch=movie_a.description,
        )
        await rec_svc.upsert_theme_profile(
            movie_b,
            genres=("Sci-Fi", "Mystery"),
            mood_tags=("time-loop", "coastal"),
            spoiler_free_pitch=movie_b.description,
        )

        recs = await rec_svc.get_similar_titles(slug_a, limit=6)
        assert any(r.slug == slug_b and r.source == "local_pgvector" for r in recs)
    finally:
        if created_ids:
            async with session_factory() as session:
                await session.execute(
                    delete(MediaTitleORM).where(MediaTitleORM.id.in_(created_ids))
                )
                await session.commit()
        await engine.dispose()
