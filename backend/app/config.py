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

    database_url: str = "postgresql+asyncpg://spoiled:spoiled_dev_password@localhost:5432/spoiled"
    redis_url: str = "redis://localhost:6379/0"

    embedding_provider: Literal["mock", "local", "openai", "gemini"] = "mock"
    embedding_dimension: int = 384
    llm_provider: Literal["mock", "openai", "gemini", "anthropic"] = "mock"
    reranker_provider: Literal["noop", "cross_encoder"] = "noop"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return a cached application settings instance."""
    return Settings()
