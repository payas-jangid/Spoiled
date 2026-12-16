"""Factory resolving ExternalMediaCatalogProvider (TMDB or offline Mock)."""

from app.adapters.metadata.mock import MockExternalMediaCatalog
from app.adapters.metadata.tmdb import TMDBMediaCatalogAdapter
from app.config import Settings
from app.domain.ports import ExternalMediaCatalogProvider


def build_metadata_catalog(settings: Settings) -> ExternalMediaCatalogProvider:
    """Return TMDB adapter when configured with an API key, else curated offline catalog."""
    if settings.metadata_provider == "tmdb" and settings.tmdb_api_key:
        return TMDBMediaCatalogAdapter(api_key=settings.tmdb_api_key)
    return MockExternalMediaCatalog()
