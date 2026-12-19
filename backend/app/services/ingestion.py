"""Application service orchestrating parsing, chunking, SHA-256 deduplication, and embedding."""

from collections.abc import Mapping

from app.domain.errors import UnsupportedSourceError
from app.domain.models import (
    IngestionJob,
    IngestionResult,
    MediaTitle,
    MediaUnit,
    StoryChunk,
    compute_content_hash,
)
from app.domain.ports import (
    ChunkRepository,
    EmbeddingProvider,
    IngestionSourceAdapter,
    TitleRepository,
)
from app.services.chunking import ChunkDraft, StructureAwareChunker


class IngestionService:
    """Ingests unit content idempotently by skipping unchanged SHA-256 chunks."""

    def __init__(
        self,
        title_repo: TitleRepository,
        chunk_repo: ChunkRepository,
        embedder: EmbeddingProvider,
        source_adapters: Mapping[str, IngestionSourceAdapter],
        chunker: StructureAwareChunker | None = None,
    ) -> None:
        self._title_repo = title_repo
        self._chunk_repo = chunk_repo
        self._embedder = embedder
        self._source_adapters = dict(source_adapters)
        self._chunker = chunker or StructureAwareChunker()

    async def ingest(self, job: IngestionJob) -> IngestionResult:
        """Parse, chunk, deduplicate via SHA-256, embed new chunks, and persist."""
        adapter = self._source_adapters.get(job.source_type)
        if adapter is None:
            raise UnsupportedSourceError(f"Unsupported source_type: '{job.source_type}'")

        title = await self._title_repo.upsert_title(
            MediaTitle(
                slug=job.title_slug,
                name=job.title_name,
                media_type=job.media_type,
                description=job.title_description,
                poster_url=job.poster_url,
            )
        )
        unit = await self._title_repo.upsert_unit(
            MediaUnit(
                title_id=title.id,
                unit_order=job.unit_order,
                label=job.unit_label,
                name=job.unit_name,
                season_number=job.season_number,
                episode_number=job.episode_number,
                chapter_number=job.chapter_number,
            )
        )

        segments = adapter.parse(job.raw_content)
        drafts = self._chunker.chunk(segments)
        if not drafts:
            return IngestionResult(
                title_id=title.id,
                unit_id=unit.id,
                unit_label=unit.label,
                total_chunks=0,
                embedded_chunks=0,
                skipped_duplicates=0,
            )

        existing_hashes = await self._chunk_repo.get_existing_hashes(title.id, unit.id)
        seen_in_batch: set[str] = set()
        new_drafts: list[tuple[ChunkDraft, str]] = []

        for draft in drafts:
            content_hash = compute_content_hash(title.id, unit.unit_order, draft.content)
            if content_hash in existing_hashes or content_hash in seen_in_batch:
                continue
            seen_in_batch.add(content_hash)
            new_drafts.append((draft, content_hash))

        if new_drafts:
            vectors = await self._embedder.embed_texts(
                [draft.content for draft, _ in new_drafts]
            )
            chunks_to_save = [
                StoryChunk(
                    title_id=title.id,
                    unit_id=unit.id,
                    unit_order=unit.unit_order,
                    unit_label=unit.label,
                    chunk_index=draft.chunk_index,
                    content=draft.content,
                    content_hash=content_hash,
                    source_type=draft.source_type,
                    scene_ref=draft.scene_ref,
                    embedding=tuple(vector),
                )
                for (draft, content_hash), vector in zip(new_drafts, vectors, strict=True)
            ]
            await self._chunk_repo.upsert_chunks(chunks_to_save)

        embedded_count = len(new_drafts)
        total_count = len(drafts)
        return IngestionResult(
            title_id=title.id,
            unit_id=unit.id,
            unit_label=unit.label,
            total_chunks=total_count,
            embedded_chunks=embedded_count,
            skipped_duplicates=total_count - embedded_count,
        )
