"""Factory resolving the configured EmbeddingProvider."""

from app.adapters.embeddings.local import LocalSentenceTransformerEmbedder
from app.adapters.embeddings.mock import DeterministicFeatureHashEmbedder
from app.adapters.embeddings.openai_compat import OpenAICompatibleEmbedder
from app.config import Settings
from app.domain.errors import ExternalDependencyError
from app.domain.ports import EmbeddingProvider


def build_embedding_provider(settings: Settings) -> EmbeddingProvider:
    """Instantiate the configured EmbeddingProvider adapter."""
    provider = settings.embedding_provider
    if provider == "mock":
        return DeterministicFeatureHashEmbedder(dimension=settings.embedding_dimension)
    if provider == "local":
        return LocalSentenceTransformerEmbedder(
            model_name=settings.local_embedding_model,
            dimension=settings.embedding_dimension,
        )
    if provider == "openai":
        return OpenAICompatibleEmbedder(
            api_url=settings.embedding_api_url,
            api_key=settings.embedding_api_key or "",
            model=settings.embedding_model,
            dimension=settings.embedding_dimension,
        )
    raise ExternalDependencyError(f"Unsupported embedding provider: {provider}")
