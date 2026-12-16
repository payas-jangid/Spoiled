"""Deterministic offline feature-hashing embedder for tests and local zero-key dev."""

import hashlib
import math
import re
from collections.abc import Sequence

_TOKEN_RE = re.compile(r"[a-z0-9']+")
_STOPWORDS = frozenset(
    {
        "a",
        "an",
        "and",
        "are",
        "at",
        "be",
        "by",
        "did",
        "do",
        "does",
        "for",
        "from",
        "how",
        "in",
        "into",
        "is",
        "it",
        "of",
        "on",
        "or",
        "that",
        "the",
        "their",
        "this",
        "to",
        "was",
        "were",
        "what",
        "when",
        "where",
        "which",
        "who",
        "whom",
        "why",
        "with",
    }
)


class DeterministicFeatureHashEmbedder:
    """Produces L2-normalized vectors via signed unigram and bigram feature hashing."""

    def __init__(self, dimension: int = 384) -> None:
        self.dimension = dimension

    def _embed_one(self, text: str) -> list[float]:
        raw_tokens = _TOKEN_RE.findall(text.lower())
        tokens = [tok for tok in raw_tokens if tok not in _STOPWORDS] or raw_tokens
        if not tokens:
            vec = [0.0] * self.dimension
            vec[0] = 1.0
            return vec

        features: list[tuple[str, float]] = [(tok, 1.5) for tok in tokens]
        features.extend((f"stem:{tok[:4]}", 0.6) for tok in tokens if len(tok) >= 5)
        features.extend(
            (f"{tokens[i]}_{tokens[i + 1]}", 0.75) for i in range(len(tokens) - 1)
        )

        vec = [0.0] * self.dimension
        for feature, weight in features:
            digest = hashlib.blake2b(feature.encode(), digest_size=8).digest()
            bucket = int.from_bytes(digest[:4], "little") % self.dimension
            sign = 1.0 if (digest[4] & 1) == 0 else -1.0
            vec[bucket] += sign * weight

        norm = math.sqrt(sum(val * val for val in vec))
        if norm == 0.0:
            vec[0] = 1.0
            return vec
        return [val / norm for val in vec]

    async def embed_texts(self, texts: Sequence[str]) -> list[list[float]]:
        """Embed all input texts deterministically."""
        return [self._embed_one(text) for text in texts]
