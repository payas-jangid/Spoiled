"""Factory resolving the configured RerankerProvider."""

from app.adapters.rerankers.cross_encoder import CrossEncoderReranker
from app.adapters.rerankers.noop import PassThroughReranker
from app.config import Settings
from app.domain.errors import ExternalDependencyError
from app.domain.ports import RerankerProvider


def build_reranker_provider(settings: Settings) -> RerankerProvider:
    """Instantiate the configured RerankerProvider."""
    if settings.reranker_provider == "noop":
        return PassThroughReranker()
    if settings.reranker_provider == "cross_encoder":
        return CrossEncoderReranker(model_name=settings.reranker_model)
    raise ExternalDependencyError(f"Unsupported reranker provider: {settings.reranker_provider}")
