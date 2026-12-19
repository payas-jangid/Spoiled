"""Unit tests for IngestionService SHA-256 deduplication and source adapter routing."""

from collections.abc import Sequence
from uuid import UUID

import pytest

from app.adapters.ingest.registry import default_source_adapters
from app.domain.errors import UnsupportedSourceError
from app.domain.models import (
    IngestionJob,
    MediaTitle,
    MediaType,
    MediaUnit,
    ProgressCursor,
    RetrievedChunk,
    StoryChunk,
)
from app.services.chunking import StructureAwareChunker
from app.services.ingestion import IngestionService


class InMemoryTitleRepo:
    def __init__(self) -> None:
        self.titles_by_slug: dict[str, MediaTitle] = {}
        self.units_by_key: dict[tuple[UUID, int], MediaUnit] = {}

    async def upsert_title(self, title: MediaTitle) -> MediaTitle:
        existing = self.titles_by_slug.get(title.slug)
        if existing is not None:
            updated = MediaTitle(
                id=existing.id,
                slug=existing.slug,
                name=title.name,
                media_type=title.media_type,
                description=title.description,
                created_at=existing.created_at,
                poster_url=(
                    title.poster_url if title.poster_url is not None else existing.poster_url
                ),
            )
            self.titles_by_slug[title.slug] = updated
            return updated
        self.titles_by_slug[title.slug] = title
        return title

    async def get_title_by_id(self, title_id: UUID) -> MediaTitle | None:
        return next((t for t in self.titles_by_slug.values() if t.id == title_id), None)

    async def get_title_by_slug(self, slug: str) -> MediaTitle | None:
        return self.titles_by_slug.get(slug)

    async def list_titles(self) -> list[MediaTitle]:
        return list(self.titles_by_slug.values())

    async def upsert_unit(self, unit: MediaUnit) -> MediaUnit:
        key = (unit.title_id, unit.unit_order)
        existing = self.units_by_key.get(key)
        if existing is not None:
            updated = MediaUnit(
                id=existing.id,
                title_id=existing.title_id,
                unit_order=unit.unit_order,
                label=unit.label,
                name=unit.name,
                season_number=unit.season_number,
                episode_number=unit.episode_number,
                chapter_number=unit.chapter_number,
            )
            self.units_by_key[key] = updated
            return updated
        self.units_by_key[key] = unit
        return unit

    async def list_units(self, title_id: UUID) -> list[MediaUnit]:
        return sorted(
            (u for u in self.units_by_key.values() if u.title_id == title_id),
            key=lambda u: u.unit_order,
        )


class InMemoryChunkRepo:
    def __init__(self) -> None:
        self.chunks_by_key: dict[tuple[UUID, str], StoryChunk] = {}

    async def upsert_chunks(self, chunks: Sequence[StoryChunk]) -> int:
        for chunk in chunks:
            self.chunks_by_key[(chunk.unit_id, chunk.content_hash)] = chunk
        return len(chunks)

    async def get_existing_hashes(self, title_id: UUID, unit_id: UUID) -> set[str]:
        return {
            chunk.content_hash
            for chunk in self.chunks_by_key.values()
            if chunk.title_id == title_id and chunk.unit_id == unit_id
        }

    async def delete_unit_chunks(self, unit_id: UUID) -> int:
        keys = [k for k in self.chunks_by_key if k[0] == unit_id]
        for k in keys:
            del self.chunks_by_key[k]
        return len(keys)

    async def search_dense(
        self,
        title_id: UUID,
        query_embedding: Sequence[float],
        max_unit_order: int,
        limit: int = 20,
    ) -> list[RetrievedChunk]:
        return []

    async def search_sparse(
        self,
        title_id: UUID,
        query_text: str,
        max_unit_order: int,
        limit: int = 20,
    ) -> list[RetrievedChunk]:
        return []


class SpyEmbedder:
    dimension = 4

    def __init__(self) -> None:
        self.calls: list[list[str]] = []

    async def embed_texts(self, texts: Sequence[str]) -> list[list[float]]:
        self.calls.append(list(texts))
        return [[1.0, 0.0, 0.0, 0.0] for _ in texts]


async def test_ingestion_skips_embedding_unchanged_chunks_on_reingest() -> None:
    title_repo = InMemoryTitleRepo()
    chunk_repo = InMemoryChunkRepo()
    embedder = SpyEmbedder()
    service = IngestionService(
        title_repo=title_repo,
        chunk_repo=chunk_repo,
        embedder=embedder,
        source_adapters=default_source_adapters(),
        chunker=StructureAwareChunker(max_chars=400, overlap_chars=40),
    )

    cursor = ProgressCursor.from_episode(1, 1)
    markdown_v1 = """# Scene 1: Forest
Jonas and Bartosz walk toward the cave at dusk.

# Scene 2: Kitchen
Hannah prepares coffee while the lights flicker.
"""
    job_v1 = IngestionJob(
        title_slug="winden-demo",
        title_name="Winden Demo",
        media_type=MediaType.TV_SHOW,
        unit_order=cursor.unit_order,
        unit_label=cursor.label,
        unit_name="Secrets",
        source_type="markdown",
        raw_content=markdown_v1,
        season_number=1,
        episode_number=1,
    )

    first = await service.ingest(job_v1)
    assert first.total_chunks == 2
    assert first.embedded_chunks == 2
    assert first.skipped_duplicates == 0
    assert len(embedder.calls) == 1

    # Re-ingesting exact same content should skip all embeddings.
    second = await service.ingest(job_v1)
    assert second.total_chunks == 2
    assert second.embedded_chunks == 0
    assert second.skipped_duplicates == 2
    assert len(embedder.calls) == 1

    # Editing only Scene 2 should embed ONLY the single modified chunk.
    markdown_v2 = """# Scene 1: Forest
Jonas and Bartosz walk toward the cave at dusk.

# Scene 2: Kitchen
Hannah finds a strange brass medallion on the table.
"""
    job_v2 = IngestionJob(
        title_slug="winden-demo",
        title_name="Winden Demo",
        media_type=MediaType.TV_SHOW,
        unit_order=cursor.unit_order,
        unit_label=cursor.label,
        unit_name="Secrets",
        source_type="markdown",
        raw_content=markdown_v2,
        season_number=1,
        episode_number=1,
    )
    third = await service.ingest(job_v2)
    assert third.total_chunks == 2
    assert third.embedded_chunks == 1
    assert third.skipped_duplicates == 1
    assert len(embedder.calls) == 2
    assert embedder.calls[1] == ["Hannah finds a strange brass medallion on the table."]


async def test_ingestion_rejects_unknown_source_type() -> None:
    service = IngestionService(
        title_repo=InMemoryTitleRepo(),
        chunk_repo=InMemoryChunkRepo(),
        embedder=SpyEmbedder(),
        source_adapters=default_source_adapters(),
    )
    job = IngestionJob(
        title_slug="test-show",
        title_name="Test Show",
        media_type=MediaType.TV_SHOW,
        unit_order=10001,
        unit_label="S01E01",
        source_type="epub",
        raw_content="hello",
    )
    with pytest.raises(UnsupportedSourceError):
        await service.ingest(job)
