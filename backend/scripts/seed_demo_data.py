"""Seed demo book and TV series content idempotently into PostgreSQL."""

import asyncio
import json
from pathlib import Path

from app.adapters.db.repositories import PostgresChunkRepository, PostgresTitleRepository
from app.adapters.db.session import build_engine, build_session_factory
from app.adapters.embeddings.factory import build_embedding_provider
from app.adapters.ingest.registry import default_source_adapters
from app.config import get_settings
from app.domain.models import IngestionJob, MediaType
from app.services.ingestion import IngestionService

DEMO_DATA_PATH = Path(__file__).resolve().parents[1] / "data" / "demo" / "sample_catalog.json"


async def seed_demo_catalog() -> None:
    """Load sample_catalog.json and ingest all units via IngestionService."""
    settings = get_settings()
    engine = build_engine(settings.database_url)
    session_factory = build_session_factory(engine)
    service = IngestionService(
        title_repo=PostgresTitleRepository(session_factory),
        chunk_repo=PostgresChunkRepository(session_factory),
        embedder=build_embedding_provider(settings),
        source_adapters=default_source_adapters(),
    )

    catalog = json.loads(DEMO_DATA_PATH.read_text(encoding="utf-8"))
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
                result = await service.ingest(job)
                print(
                    f"[{title_entry['slug']} {result.unit_label}] "
                    f"total={result.total_chunks} embedded={result.embedded_chunks} "
                    f"skipped={result.skipped_duplicates}"
                )
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(seed_demo_catalog())
