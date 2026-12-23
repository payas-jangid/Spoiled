"""Integration tests for PostgresGraphRepository spoiler gating and earliest-intro upsert."""

from uuid import uuid4

from sqlalchemy import delete

from app.adapters.db.graph_repository import PostgresGraphRepository
from app.adapters.db.models import MediaTitleORM
from app.adapters.db.repositories import PostgresTitleRepository
from app.adapters.db.session import build_engine, build_session_factory
from app.adapters.llm.graph_extractor import LLMGraphExtractor
from app.adapters.llm.mock import MockGroundedLLM
from app.config import get_settings
from app.domain.models import (
    ExtractedEntity,
    ExtractedGraphPayload,
    ExtractedRelation,
    MediaTitle,
    MediaType,
    ProgressCursor,
)
from app.services.graph import GraphService


async def test_postgres_graph_repository_enforces_reveal_and_expiry_bounds() -> None:
    settings = get_settings()
    engine = build_engine(settings.database_url)
    session_factory = build_session_factory(engine)
    slug = f"pg-graph-{uuid4().hex[:8]}"
    title_id = None

    try:
        title_repo = PostgresTitleRepository(session_factory)
        title = await title_repo.upsert_title(
            MediaTitle(slug=slug, name="PG Graph Mystery", media_type=MediaType.TV_SHOW)
        )
        title_id = title.id

        graph_service = GraphService(
            title_repo=title_repo,
            graph_repo=PostgresGraphRepository(session_factory),
            extractor=LLMGraphExtractor(MockGroundedLLM()),
        )

        s1e1 = ProgressCursor.from_episode(1, 1)
        s1e3 = ProgressCursor.from_episode(1, 3)
        s2e1 = ProgressCursor.from_episode(2, 1)

        await graph_service.ingest_structured(
            slug=slug,
            cursor=s1e1,
            payload=ExtractedGraphPayload(
                entities=(
                    ExtractedEntity(
                        "Julian",
                        "character",
                        "Friendly watchmaker",
                        image_url="/characters/julian.svg",
                    ),
                    ExtractedEntity("Signal Bay", "location", "Coastal town"),
                ),
                relations=(
                    ExtractedRelation(
                        "Julian",
                        "Signal Bay",
                        "lives_in",
                        "Repairs watches in Signal Bay.",
                        valid_until_unit_order=s2e1.unit_order,
                    ),
                ),
            ),
        )

        # Upsert Julian again at S02E01; his introduced_at_unit_order must remain S01E01.
        await graph_service.ingest_structured(
            slug=slug,
            cursor=s2e1,
            payload=ExtractedGraphPayload(
                entities=(
                    ExtractedEntity("Julian", "character", "Later mention"),
                    ExtractedEntity("Mateo", "character", "Missing brother from 1994"),
                ),
                relations=(
                    ExtractedRelation(
                        "Julian",
                        "Mateo",
                        "secretly_is",
                        "Julian is actually Mateo.",
                    ),
                ),
            ),
        )

        # Re-ingest S02E01 idempotently to verify unique constraint updates without duplicates.
        await graph_service.ingest_structured(
            slug=slug,
            cursor=s2e1,
            payload=ExtractedGraphPayload(
                entities=(ExtractedEntity("Mateo"),),
                relations=(
                    ExtractedRelation("Julian", "Mateo", "secretly_is", "Julian is Mateo."),
                ),
            ),
        )

        early = await graph_service.get_graph(slug, s1e3)
        assert {e.canonical_name for e in early.entities} == {"Julian", "Signal Bay"}
        julian_early = next(e for e in early.entities if e.canonical_name == "Julian")
        assert julian_early.introduced_at_unit_order == s1e1.unit_order
        assert julian_early.image_url == "/characters/julian.svg"
        assert [r.relation_type for r in early.relations] == ["lives_in"]

        late = await graph_service.get_graph(slug, s2e1)
        assert {e.canonical_name for e in late.entities} == {"Julian", "Mateo", "Signal Bay"}
        julian_late = next(e for e in late.entities if e.canonical_name == "Julian")
        assert julian_late.image_url == "/characters/julian.svg"
        assert [r.relation_type for r in late.relations] == ["secretly_is"]

        # Verify TMDB Cast placeholder upgrades to real intro timestamp while keeping image_url.
        await graph_service.ingest_structured(
            slug=slug,
            cursor=ProgressCursor(unit_order=15, label="Cast"),
            payload=ExtractedGraphPayload(
                entities=(
                    ExtractedEntity(
                        "Mr. Kramer",
                        "character",
                        "Portrayed by Damon Gupton.",
                        image_url="https://image.tmdb.org/t/p/w185/kramer.jpg",
                    ),
                ),
            ),
        )
        await graph_service.ingest_structured(
            slug=slug,
            cursor=ProgressCursor.from_timestamp(75),
            payload=ExtractedGraphPayload(
                entities=(
                    ExtractedEntity("Mr. Kramer", "character", "Conductor at Carnegie Hall."),
                ),
            ),
        )
        upgraded_graph = await graph_service.get_graph(slug, ProgressCursor.from_timestamp(90))
        kramer = next(e for e in upgraded_graph.entities if e.canonical_name == "Mr. Kramer")
        assert kramer.introduced_unit_label == "01:15:00"
        assert kramer.introduced_at_unit_order == 75
        assert kramer.description == "Conductor at Carnegie Hall."
        assert kramer.image_url == "https://image.tmdb.org/t/p/w185/kramer.jpg"
    finally:
        if title_id is not None:
            async with session_factory() as session:
                await session.execute(delete(MediaTitleORM).where(MediaTitleORM.id == title_id))
                await session.commit()
        await engine.dispose()
