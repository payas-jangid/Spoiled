"""Optional local SentenceTransformer embeddings adapter."""

import asyncio
from collections.abc import Sequence
from typing import Any

from app.domain.errors import ExternalDependencyError


class LocalSentenceTransformerEmbedder:
    """Runs a local HuggingFace SentenceTransformer model off the event loop."""

    def __init__(self, model_name: str = "BAAI/bge-small-en-v1.5", dimension: int = 384) -> None:
        try:
            from sentence_transformers import SentenceTransformer
        except ImportError as exc:
            raise ExternalDependencyError(
                "Local embeddings require 'sentence-transformers' to be installed."
            ) from exc

        self._model: Any = SentenceTransformer(model_name)
        self.dimension = dimension

    def _encode_sync(self, texts: list[str]) -> list[list[float]]:
        vectors = self._model.encode(texts, normalize_embeddings=True)
        return [vec.tolist() for vec in vectors]

    async def embed_texts(self, texts: Sequence[str]) -> list[list[float]]:
        if not texts:
            return []
        return await asyncio.to_thread(self._encode_sync, list(texts))
