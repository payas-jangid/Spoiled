"""Unit tests for embedding adapters and semantic feature hashing."""

import math

from app.adapters.embeddings.factory import build_embedding_provider
from app.adapters.embeddings.mock import DeterministicFeatureHashEmbedder
from app.config import Settings


def _cosine(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b, strict=True))


async def test_mock_embedder_returns_normalized_deterministic_vectors() -> None:
    embedder = DeterministicFeatureHashEmbedder(dimension=384)
    vectors = await embedder.embed_texts(
        [
            "Jonas finds the brass watch in the Winden cave.",
            "Jonas discovers a brass watch inside the cave.",
            "Holmes plays his violin at Baker Street.",
        ]
    )

    assert len(vectors) == 3
    for vec in vectors:
        assert len(vec) == 384
        norm = math.sqrt(sum(v * v for v in vec))
        assert math.isclose(norm, 1.0, rel_tol=1e-6)

    sim_related = _cosine(vectors[0], vectors[1])
    sim_unrelated = _cosine(vectors[0], vectors[2])
    assert sim_related > sim_unrelated
    assert sim_related > 0.3


async def test_mock_embedder_handles_empty_input() -> None:
    embedder = DeterministicFeatureHashEmbedder(dimension=384)
    assert await embedder.embed_texts([]) == []


def test_embedding_factory_builds_mock_provider_by_default() -> None:
    provider = build_embedding_provider(Settings())
    assert isinstance(provider, DeterministicFeatureHashEmbedder)
    assert provider.dimension == 384
