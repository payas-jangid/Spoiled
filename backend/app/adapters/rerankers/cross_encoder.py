"""Optional CrossEncoder reranker using sentence-transformers."""

import asyncio
from collections.abc import Sequence
from typing import Any

from app.domain.errors import ExternalDependencyError
from app.domain.models import RetrievedChunk


class CrossEncoderReranker:
    """Reranks hybrid retrieval candidates using a cross-encoder model."""

    def __init__(self, model_name: str = "BAAI/bge-reranker-base") -> None:
        try:
            from sentence_transformers import CrossEncoder
        except ImportError as exc:
            raise ExternalDependencyError(
                "CrossEncoder reranking requires 'sentence-transformers' to be installed."
            ) from exc

        self._model: Any = CrossEncoder(model_name)

    def _predict_sync(self, pairs: list[tuple[str, str]]) -> list[float]:
        scores = self._model.predict(pairs)
        return [float(score) for score in scores]

    async def rerank(
        self,
        query: str,
        candidates: Sequence[RetrievedChunk],
        top_k: int,
    ) -> list[RetrievedChunk]:
        if not candidates or top_k <= 0:
            return []

        pairs = [(query, item.chunk.content) for item in candidates]
        scores = await asyncio.to_thread(self._predict_sync, pairs)
        scored = [
            RetrievedChunk(
                chunk=item.chunk,
                dense_rank=item.dense_rank,
                sparse_rank=item.sparse_rank,
                score=score,
            )
            for item, score in zip(candidates, scores, strict=True)
        ]
        scored.sort(key=lambda item: -item.score)
        return scored[:top_k]
