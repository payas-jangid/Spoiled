"""Unit tests for Reciprocal Rank Fusion and spoiler-safe RetrievalService."""

from collections.abc import Sequence
from uuid import UUID, uuid4

from app.adapters.embeddings.mock import DeterministicFeatureHashEmbedder
from app.domain.models import ProgressCursor, RetrievedChunk, StoryChunk
from app.services.retrieval import RetrievalService, reciprocal_rank_fusion


def _make_chunk(
    title_id: UUID,
    unit_order: int,
    label: str,
    content: str,
    idx: int = 0,
) -> StoryChunk:
    return StoryChunk(
        title_id=title_id,
        unit_id=uuid4(),
        unit_order=unit_order,
        unit_label=label,
        chunk_index=idx,
        content=content,
        content_hash=f"hash-{unit_order}-{idx}",
    )


class LeakyFakeChunkRepo:
    """Simulates a buggy repository returning future chunks to test defense-in-depth."""

    def __init__(self, dense: list[RetrievedChunk], sparse: list[RetrievedChunk]) -> None:
        self._dense = dense
        self._sparse = sparse

    async def upsert_chunks(self, chunks: Sequence[StoryChunk]) -> int:
        return 0

    async def get_existing_hashes(self, title_id: UUID, unit_id: UUID) -> set[str]:
        return set()

    async def delete_unit_chunks(self, unit_id: UUID) -> int:
        return 0

    async def search_dense(
        self,
        title_id: UUID,
        query_embedding: Sequence[float],
        max_unit_order: int,
        limit: int = 20,
    ) -> list[RetrievedChunk]:
        return self._dense[:limit]

    async def search_sparse(
        self,
        title_id: UUID,
        query_text: str,
        max_unit_order: int,
        limit: int = 20,
    ) -> list[RetrievedChunk]:
        return self._sparse[:limit]


class IdentityReranker:
    async def rerank(
        self,
        query: str,
        candidates: Sequence[RetrievedChunk],
        top_k: int,
    ) -> list[RetrievedChunk]:
        return list(candidates[:top_k])


def test_rrf_boosts_chunks_appearing_in_both_dense_and_sparse() -> None:
    title_id = uuid4()
    c1 = _make_chunk(title_id, 10001, "S01E01", "Dense-only top hit")
    c2 = _make_chunk(title_id, 10002, "S01E02", "Overlap hit in both lists")
    c3 = _make_chunk(title_id, 10003, "S01E03", "Sparse-only top hit")

    dense = [
        RetrievedChunk(chunk=c1, dense_rank=1, score=0.9),
        RetrievedChunk(chunk=c2, dense_rank=2, score=0.8),
    ]
    sparse = [
        RetrievedChunk(chunk=c3, sparse_rank=1, score=0.7),
        RetrievedChunk(chunk=c2, sparse_rank=2, score=0.6),
    ]

    fused = reciprocal_rank_fusion(dense, sparse, k=60)
    assert fused[0].chunk.id == c2.id
    assert fused[0].dense_rank == 2
    assert fused[0].sparse_rank == 2


async def test_retrieval_service_filters_future_leaks_and_low_similarity_noise() -> None:
    title_id = uuid4()
    ep1 = _make_chunk(title_id, 10001, "S01E01", "Relevant past clue")
    ep1_noise = _make_chunk(title_id, 10001, "S01E01", "Unrelated weather line", idx=1)
    future_ep = _make_chunk(title_id, 20001, "S02E01", "Future season twist")

    repo = LeakyFakeChunkRepo(
        dense=[
            RetrievedChunk(chunk=future_ep, dense_rank=1, score=0.99),
            RetrievedChunk(chunk=ep1, dense_rank=2, score=0.45),
            RetrievedChunk(chunk=ep1_noise, dense_rank=3, score=0.04),
        ],
        sparse=[
            RetrievedChunk(chunk=future_ep, sparse_rank=1, score=1.2),
        ],
    )
    service = RetrievalService(
        chunk_repo=repo,
        embedder=DeterministicFeatureHashEmbedder(dimension=384),
        reranker=IdentityReranker(),
        min_dense_similarity=0.15,
    )

    results = await service.retrieve(
        title_id=title_id,
        query="clue",
        cursor=ProgressCursor.from_episode(1, 3),
        top_k=5,
    )

    assert [r.chunk.id for r in results] == [ep1.id]
