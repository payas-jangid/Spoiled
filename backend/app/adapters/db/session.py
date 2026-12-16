"""Async SQLAlchemy engine, session factory, and declarative Base."""

from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    """Declarative base for all ORM models."""


def normalize_asyncpg_url(database_url: str) -> tuple[str, dict[str, object]]:
    """Convert Neon/Render/Supabase Postgres URLs to asyncpg-compatible URL + connect_args."""
    url = database_url.strip()
    if url.startswith("postgres://"):
        url = "postgresql+asyncpg://" + url[len("postgres://") :]
    elif url.startswith("postgresql://"):
        url = "postgresql+asyncpg://" + url[len("postgresql://") :]

    parsed = urlparse(url)
    query_pairs = parse_qsl(parsed.query, keep_blank_values=True)
    filtered: list[tuple[str, str]] = []
    connect_args: dict[str, object] = {}

    for key, value in query_pairs:
        lowered = key.lower()
        if lowered == "sslmode":
            if value.lower() in {"require", "verify-ca", "verify-full"}:
                connect_args["ssl"] = "require"
        elif lowered == "ssl":
            if value.lower() in {"true", "1", "require"}:
                connect_args["ssl"] = "require"
        elif lowered == "channel_binding":
            continue
        else:
            filtered.append((key, value))

    clean_url = urlunparse(parsed._replace(query=urlencode(filtered)))
    return clean_url, connect_args


def build_engine(database_url: str, echo: bool = False) -> AsyncEngine:
    """Create an async SQLAlchemy engine configured for PostgreSQL."""
    clean_url, connect_args = normalize_asyncpg_url(database_url)
    return create_async_engine(
        clean_url,
        echo=echo,
        pool_pre_ping=True,
        pool_size=20,
        max_overflow=20,
        connect_args=connect_args,
    )


def build_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    """Create an async session maker bound to the given engine."""
    return async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
