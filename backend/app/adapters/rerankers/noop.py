"""Pass-through reranker preserving RRF ordering."""

from collections.abc import Sequence

from app.domain.models import RetrievedChunk


class PassThroughReranker:
    """Default reranker returning the top_k RRF-scored candidates unchanged."""

    async def rerank(
        self,
        query: str,
        candidates: Sequence[RetrievedChunk],
        top_k: int,
    ) -> list[RetrievedChunk]:
        if top_k <= 0:
            return []
        return list(candidates[:top_k])
