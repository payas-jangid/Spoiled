"""Seed demo books, TV series, movies, graphs, watch-club rooms, trivia, and similarity profiles."""

import asyncio
import json
from pathlib import Path

from app.adapters.cache.event_bus import InMemoryEventBus
from app.adapters.db.graph_repository import PostgresGraphRepository
from app.adapters.db.repositories import PostgresChunkRepository, PostgresTitleRepository
from app.adapters.db.session import build_engine, build_session_factory
from app.adapters.db.similarity_repository import PostgresTitleSimilarityRepository
from app.adapters.db.trivia_repository import PostgresTriviaRepository
from app.adapters.db.watch_club_repository import PostgresWatchClubRepository
from app.adapters.embeddings.factory import build_embedding_provider
from app.adapters.ingest.registry import default_source_adapters
from app.adapters.llm.factory import build_llm_provider
from app.adapters.llm.graph_extractor import LLMGraphExtractor
from app.adapters.metadata.factory import build_metadata_catalog
from app.config import get_settings
from app.domain.models import (
    ExtractedEntity,
    ExtractedGraphPayload,
    ExtractedRelation,
    IngestionJob,
    MediaType,
    ProgressCursor,
    TriviaCategory,
)
from app.services.graph import GraphService
from app.services.ingestion import IngestionService
from app.services.recommendations import RecommendationService
from app.services.trivia import TriviaService
from app.services.watch_club import WatchClubService

DEMO_DIR = Path(__file__).resolve().parents[1] / "data" / "demo"
DEMO_DATA_PATH = DEMO_DIR / "sample_catalog.json"
DEMO_GRAPH_PATH = DEMO_DIR / "sample_graph.json"
DEMO_TRIVIA_PATH = DEMO_DIR / "sample_trivia.json"

DEMO_THEME_PROFILES: dict[str, tuple[tuple[str, ...], tuple[str, ...], str]] = {
    "study-in-scarlet": (
        ("Mystery", "Crime", "Classic"),
        ("deductive", "victorian", "investigative"),
        "Razor-sharp Victorian detective fiction pairing observant deduction with dark conspiracy.",
    ),
    "clockwork-paradox": (
        ("Sci-Fi", "Mystery", "Thriller"),
        ("time-loop", "atmospheric", "puzzle-box"),
        "Moody coastal mystery unraveling frozen clocks, missing scientists, and buried archives.",
    ),
    "glass-observatory": (
        ("Sci-Fi", "Mystery", "Thriller"),
        ("claustrophobic", "atmospheric", "whistleblower-puzzle"),
        "Snowbound Alpine mystery blending acoustic anomalies, vaults, and cover-ups.",
    ),
}


async def seed_demo_catalog() -> None:
    """Load demo titles, graphs, trivia, rooms, and similarity profiles idempotently."""
    settings = get_settings()
    engine = build_engine(settings.database_url)
    session_factory = build_session_factory(engine)
    embedder = build_embedding_provider(settings)

    title_repo = PostgresTitleRepository(session_factory)
    ingestion_service = IngestionService(
        title_repo=title_repo,
        chunk_repo=PostgresChunkRepository(session_factory),
        embedder=embedder,
        source_adapters=default_source_adapters(),
    )
    graph_service = GraphService(
        title_repo=title_repo,
        graph_repo=PostgresGraphRepository(session_factory),
        extractor=LLMGraphExtractor(build_llm_provider(settings)),
    )
    watch_room_repo = PostgresWatchClubRepository(session_factory)
    watch_service = WatchClubService(
        title_repo=title_repo,
        room_repo=watch_room_repo,
        event_bus=InMemoryEventBus(),
    )
    trivia_service = TriviaService(
        title_repo=title_repo,
        trivia_repo=PostgresTriviaRepository(session_factory),
    )
    rec_service = RecommendationService(
        title_repo=title_repo,
        similarity_repo=PostgresTitleSimilarityRepository(session_factory),
        embedder=embedder,
        external_catalog=build_metadata_catalog(settings),
    )

    catalog = json.loads(DEMO_DATA_PATH.read_text(encoding="utf-8"))
    graph_catalog = json.loads(DEMO_GRAPH_PATH.read_text(encoding="utf-8"))
    trivia_catalog = json.loads(DEMO_TRIVIA_PATH.read_text(encoding="utf-8"))

    try:
        for title_entry in catalog:
            for unit_entry in title_entry["units"]:
                job = IngestionJob(
                    title_slug=title_entry["slug"],
                    title_name=title_entry["name"],
                    title_description=title_entry.get("description", ""),
                    media_type=MediaType(title_entry["media_type"]),
                    unit_order=int(unit_entry["unit_order"]),
                    unit_label=unit_entry["unit_label"],
                    unit_name=unit_entry.get("unit_name", ""),
                    source_type=unit_entry["source_type"],
                    raw_content=unit_entry["raw_content"],
                    season_number=unit_entry.get("season_number"),
                    episode_number=unit_entry.get("episode_number"),
                    chapter_number=unit_entry.get("chapter_number"),
                    poster_url=title_entry.get("poster_url"),
                )
                result = await ingestion_service.ingest(job)
                print(
                    f"[{title_entry['slug']} {result.unit_label}] "
                    f"total={result.total_chunks} embedded={result.embedded_chunks} "
                    f"skipped={result.skipped_duplicates}"
                )

            title_obj = await title_repo.get_title_by_slug(title_entry["slug"])
            if title_obj is not None:
                genres, moods, pitch = DEMO_THEME_PROFILES.get(
                    title_obj.slug,
                    ((), (), title_obj.description),
                )
                await rec_service.upsert_theme_profile(
                    title_obj,
                    genres=genres,
                    mood_tags=moods,
                    spoiler_free_pitch=pitch,
                )

        for graph_entry in graph_catalog:
            slug = graph_entry["slug"]
            for snapshot in graph_entry["snapshots"]:
                cursor = ProgressCursor(
                    unit_order=int(snapshot["unit_order"]),
                    label=snapshot["unit_label"],
                )
                payload = ExtractedGraphPayload(
                    entities=tuple(
                        ExtractedEntity(
                            name=e["name"],
                            entity_type=e.get("entity_type", "character"),
                            description=e.get("description", ""),
                            image_url=e.get("image_url"),
                        )
                        for e in snapshot["entities"]
                    ),
                    relations=tuple(
                        ExtractedRelation(
                            source_name=r["source_name"],
                            target_name=r["target_name"],
                            relation_type=r["relation_type"],
                            summary=r["summary"],
                            valid_until_unit_order=r.get("valid_until_unit_order"),
                        )
                        for r in snapshot["relations"]
                    ),
                )
                g_res = await graph_service.ingest_structured(slug, cursor, payload)
                print(
                    f"[graph {slug} {g_res.unit_label}] "
                    f"entities={g_res.entities_upserted} relations={g_res.relations_upserted}"
                )

        for trivia_entry in trivia_catalog:
            slug = trivia_entry["slug"]
            for item in trivia_entry["items"]:
                t_cursor = ProgressCursor(
                    unit_order=int(item["revealed_at_unit_order"]),
                    label=item["revealed_unit_label"],
                )
                await trivia_service.add_trivia(
                    title_slug=slug,
                    cursor=t_cursor,
                    category=TriviaCategory(item["category"]),
                    prompt=item["prompt"],
                    fact=item["fact"],
                    scene_ref=item.get("scene_ref"),
                    author="Spoiled Curated",
                )
            print(f"[trivia {slug}] seeded={len(trivia_entry['items'])}")

        starter_rooms = [
            (
                "clockwork-paradox",
                "signal-bay-watch",
                "Signal Bay Watch Party",
                [
                    (
                        "Aarav",
                        "That frozen 04:17 harbor clock opening hooked me immediately.",
                        ProgressCursor.from_episode(1, 1),
                    ),
                    (
                        "Diya",
                        "Wait—Dr. Aris Thorne claiming he sealed the tunnel "
                        "for safety feels shady.",
                        ProgressCursor.from_episode(1, 3),
                    ),
                    (
                        "Rohan",
                        "Mind blown that Julian was actually Elena's brother Mateo all along!",
                        ProgressCursor.from_episode(2, 1),
                    ),
                ],
            ),
            (
                "study-in-scarlet",
                "baker-street-club",
                "221B Reading Club",
                [
                    (
                        "Meera",
                        "Holmes deducing RACHE means revenge instead of Rachel is classic.",
                        ProgressCursor.from_chapter(3),
                    ),
                    (
                        "Kabir",
                        "Jefferson Hope's two-pill trap confession in Chapter 5 was wild!",
                        ProgressCursor.from_chapter(5),
                    ),
                ],
            ),
            (
                "glass-observatory",
                "observatory-screening",
                "Midnight Observatory Screening",
                [
                    (
                        "Neha",
                        "The cold-open acoustic footsteps in the glass dome gave me chills.",
                        ProgressCursor.from_timestamp(15),
                    ),
                    (
                        "Dev",
                        "Marcus tuning the array to leak the 1998 prism logs at the end!",
                        ProgressCursor.from_timestamp(78),
                    ),
                ],
            ),
        ]
        for slug, room_slug, room_name, starter_msgs in starter_rooms:
            room = await watch_service.create_room(slug, room_slug, room_name)
            existing_msgs = await watch_room_repo.list_messages(room.id, limit=1)
            if not existing_msgs:
                for author, body, cursor in starter_msgs:
                    await watch_service.post_message(room.id, author, body, cursor)
                print(f"[watch {slug} {room_slug}] seeded={len(starter_msgs)}")
            else:
                print(f"[watch {slug} {room_slug}] seeded=0 (already populated)")
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(seed_demo_catalog())
