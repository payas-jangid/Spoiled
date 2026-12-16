"""Hybrid spoiler-gated retrieval service using Reciprocal Rank Fusion (RRF)."""

import asyncio
import time
from collections.abc import Sequence
from dataclasses import dataclass
from uuid import UUID

from app.domain.models import ProgressCursor, RetrievedChunk, StoryChunk
from app.domain.ports import (
    ChunkRepository,
    EmbeddingProvider,
    MetricsRecorder,
    RerankerProvider,
)
from app.services.metrics import NoOpMetricsRecorder


@dataclass(slots=True)
class _FusionAccumulator:
    chunk: StoryChunk
    dense_rank: int | None = None
    sparse_rank: int | None = None
    score: float = 0.0


def reciprocal_rank_fusion(
    dense_results: Sequence[RetrievedChunk],
    sparse_results: Sequence[RetrievedChunk],
    *,
    k: int = 60,
    dense_weight: float = 1.0,
    sparse_weight: float = 1.0,
) -> list[RetrievedChunk]:
    """Merge dense and sparse rankings deterministically using Reciprocal Rank Fusion."""
    accumulators: dict[UUID, _FusionAccumulator] = {}

    for fallback_idx, item in enumerate(dense_results, start=1):
        rank = item.dense_rank if item.dense_rank is not None else fallback_idx
        acc = accumulators.get(item.chunk.id)
        if acc is None:
            acc = _FusionAccumulator(chunk=item.chunk)
            accumulators[item.chunk.id] = acc
        acc.dense_rank = rank
        acc.score += dense_weight / (k + rank)

    for fallback_idx, item in enumerate(sparse_results, start=1):
        rank = item.sparse_rank if item.sparse_rank is not None else fallback_idx
        acc = accumulators.get(item.chunk.id)
        if acc is None:
            acc = _FusionAccumulator(chunk=item.chunk)
            accumulators[item.chunk.id] = acc
        acc.sparse_rank = rank
        acc.score += sparse_weight / (k + rank)

    merged = [
        RetrievedChunk(
            chunk=acc.chunk,
            dense_rank=acc.dense_rank,
            sparse_rank=acc.sparse_rank,
            score=acc.score,
        )
        for acc in accumulators.values()
    ]
    merged.sort(
        key=lambda r: (-r.score, r.chunk.unit_order, r.chunk.chunk_index, str(r.chunk.id))
    )
    return merged


class RetrievalService:
    """Executes spoiler-safe hybrid retrieval (pgvector + tsvector + RRF + rerank)."""

    def __init__(
        self,
        chunk_repo: ChunkRepository,
        embedder: EmbeddingProvider,
        reranker: RerankerProvider,
        min_dense_similarity: float = 0.15,
        rrf_k: int = 60,
        metrics: MetricsRecorder | None = None,
    ) -> None:
        self._chunk_repo = chunk_repo
        self._embedder = embedder
        self._reranker = reranker
        self._min_dense_similarity = min_dense_similarity
        self._rrf_k = rrf_k
        self._metrics = metrics or NoOpMetricsRecorder()

    async def retrieve(
        self,
        title_id: UUID,
        query: str,
        cursor: ProgressCursor,
        *,
        top_k: int = 5,
        candidate_limit: int = 20,
    ) -> list[RetrievedChunk]:
        """Retrieve top_k relevant chunks strictly at or before cursor."""
        start = time.perf_counter()
        try:
            cleaned = query.strip()
            if not cleaned or top_k <= 0:
                return []

            [query_vector] = await self._embedder.embed_texts([cleaned])
            dense_raw, sparse_raw = await asyncio.gather(
                self._chunk_repo.search_dense(
                    title_id=title_id,
                    query_embedding=query_vector,
                    max_unit_order=cursor.unit_order,
                    limit=candidate_limit,
                ),
                self._chunk_repo.search_sparse(
                    title_id=title_id,
                    query_text=cleaned,
                    max_unit_order=cursor.unit_order,
                    limit=candidate_limit,
                ),
            )

            # Defense-in-depth: never allow future chunks even if a repository adapter errs.
            safe_sparse = [item for item in sparse_raw if cursor.allows(item.chunk.unit_order)]
            sparse_ids = {item.chunk.id for item in safe_sparse}
            safe_dense = [
                item
                for item in dense_raw
                if cursor.allows(item.chunk.unit_order)
                and (item.score >= self._min_dense_similarity or item.chunk.id in sparse_ids)
            ]

            fused = reciprocal_rank_fusion(safe_dense, safe_sparse, k=self._rrf_k)
            if not fused:
                return []

            return await self._reranker.rerank(
                cleaned,
                fused[: max(top_k * 3, top_k)],
                top_k=top_k,
            )
        finally:
            self._metrics.record_retrieval(time.perf_counter() - start)
