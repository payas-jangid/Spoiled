"""Seed demo book, TV series chunks, and character graphs idempotently into PostgreSQL."""

import asyncio
import json
from pathlib import Path

from app.adapters.db.graph_repository import PostgresGraphRepository
from app.adapters.db.repositories import PostgresChunkRepository, PostgresTitleRepository
from app.adapters.db.session import build_engine, build_session_factory
from app.adapters.embeddings.factory import build_embedding_provider
from app.adapters.ingest.registry import default_source_adapters
from app.adapters.llm.factory import build_llm_provider
from app.adapters.llm.graph_extractor import LLMGraphExtractor
from app.config import get_settings
from app.domain.models import (
    ExtractedEntity,
    ExtractedGraphPayload,
    ExtractedRelation,
    IngestionJob,
    MediaType,
    ProgressCursor,
)
from app.services.graph import GraphService
from app.services.ingestion import IngestionService

DEMO_DIR = Path(__file__).resolve().parents[1] / "data" / "demo"
DEMO_DATA_PATH = DEMO_DIR / "sample_catalog.json"
DEMO_GRAPH_PATH = DEMO_DIR / "sample_graph.json"


async def seed_demo_catalog() -> None:
    """Load sample_catalog.json and sample_graph.json into PostgreSQL idempotently."""
    settings = get_settings()
    engine = build_engine(settings.database_url)
    session_factory = build_session_factory(engine)

    title_repo = PostgresTitleRepository(session_factory)
    ingestion_service = IngestionService(
        title_repo=title_repo,
        chunk_repo=PostgresChunkRepository(session_factory),
        embedder=build_embedding_provider(settings),
        source_adapters=default_source_adapters(),
    )
    graph_service = GraphService(
        title_repo=title_repo,
        graph_repo=PostgresGraphRepository(session_factory),
        extractor=LLMGraphExtractor(build_llm_provider(settings)),
    )

    catalog = json.loads(DEMO_DATA_PATH.read_text(encoding="utf-8"))
    graph_catalog = json.loads(DEMO_GRAPH_PATH.read_text(encoding="utf-8"))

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
                )
                result = await ingestion_service.ingest(job)
                print(
                    f"[{title_entry['slug']} {result.unit_label}] "
                    f"total={result.total_chunks} embedded={result.embedded_chunks} "
                    f"skipped={result.skipped_duplicates}"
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
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(seed_demo_catalog())
