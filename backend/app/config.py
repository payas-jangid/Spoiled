"""Application configuration loaded from environment variables."""

from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime settings for the Spoiled backend."""

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Spoiled"
    app_env: Literal["development", "test", "production"] = "development"
    app_debug: bool = False
    api_v1_prefix: str = "/api/v1"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000"

    database_url: str = "postgresql+asyncpg://spoiled:spoiled_dev_password@localhost:5433/spoiled"
    redis_url: str = "redis://localhost:6380/0"

    embedding_provider: Literal["mock", "local", "openai", "gemini"] = "mock"
    embedding_dimension: int = 384
    embedding_model: str = "text-embedding-3-small"
    embedding_api_url: str = "https://api.openai.com/v1/embeddings"
    embedding_api_key: str | None = None
    local_embedding_model: str = "BAAI/bge-small-en-v1.5"
    llm_provider: Literal["mock", "openai", "gemini", "anthropic"] = "mock"
    llm_model: str = "gpt-4o-mini"
    llm_api_url: str = "https://api.openai.com/v1/chat/completions"
    llm_api_key: str | None = None
    reranker_provider: Literal["noop", "cross_encoder"] = "noop"
    reranker_model: str = "BAAI/bge-reranker-base"
    min_dense_similarity: float = 0.15
    qa_cache_ttl_seconds: int = 300
    metadata_provider: Literal["mock", "tmdb"] = "mock"
    tmdb_api_key: str | None = None


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return a cached application settings instance."""
    return Settings()
