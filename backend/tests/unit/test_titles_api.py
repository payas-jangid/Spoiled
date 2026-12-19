"""Unit tests for title catalog and sync/async ingestion API routes."""

from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.adapters.ingest.registry import default_source_adapters
from app.container import get_ingestion_queue, get_ingestion_service, get_title_repository
from app.main import create_app
from app.services.ingestion import IngestionService
from tests.unit.test_ingestion_service import (
    InMemoryChunkRepo,
    InMemoryTitleRepo,
    SpyEmbedder,
)
from tests.unit.test_ingestion_worker import FakeIngestionQueue


@pytest.fixture
def api_app() -> Iterator[tuple[FastAPI, InMemoryTitleRepo, FakeIngestionQueue]]:
    app = create_app()
    title_repo = InMemoryTitleRepo()
    chunk_repo = InMemoryChunkRepo()
    embedder = SpyEmbedder()
    queue = FakeIngestionQueue()
    service = IngestionService(
        title_repo=title_repo,
        chunk_repo=chunk_repo,
        embedder=embedder,
        source_adapters=default_source_adapters(),
    )
    app.dependency_overrides[get_title_repository] = lambda: title_repo
    app.dependency_overrides[get_ingestion_service] = lambda: service
    app.dependency_overrides[get_ingestion_queue] = lambda: queue
    yield app, title_repo, queue
    app.dependency_overrides.clear()


async def test_sync_ingest_then_list_titles_and_units(
    api_app: tuple[FastAPI, InMemoryTitleRepo, FakeIngestionQueue],
) -> None:
    app, _, _ = api_app
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(
            "/api/v1/titles/clockwork-paradox/ingest",
            json={
                "title_name": "The Clockwork Paradox",
                "media_type": "tv_show",
                "unit_order": 10001,
                "unit_label": "S01E01",
                "unit_name": "Ticking Vault",
                "source_type": "markdown",
                "raw_content": "# Opening\nElena discovers the vault beneath the observatory.",
                "season_number": 1,
                "episode_number": 1,
                "poster_url": "https://example.com/clockwork-poster.jpg",
                "async_mode": False,
            },
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "completed"
        assert body["embedded_chunks"] == 1
        assert body["skipped_duplicates"] == 0

        titles_resp = await client.get("/api/v1/titles")
        assert titles_resp.status_code == 200
        titles_body = titles_resp.json()
        assert [item["slug"] for item in titles_body] == ["clockwork-paradox"]
        assert titles_body[0]["poster_url"] == "https://example.com/clockwork-poster.jpg"

        units_resp = await client.get("/api/v1/titles/clockwork-paradox/units")
        assert units_resp.status_code == 200
        assert [u["label"] for u in units_resp.json()] == ["S01E01"]


async def test_async_ingest_enqueues_job_and_returns_202(
    api_app: tuple[FastAPI, InMemoryTitleRepo, FakeIngestionQueue],
) -> None:
    app, _, queue = api_app
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(
            "/api/v1/titles/study-in-scarlet/ingest",
            json={
                "title_name": "A Study in Scarlet",
                "media_type": "book",
                "unit_order": 1,
                "unit_label": "Ch. 1",
                "source_type": "chapter",
                "raw_content": "# Chapter 1\nWatson returns from Afghanistan.",
                "chapter_number": 1,
                "async_mode": True,
            },
        )

    assert resp.status_code == 202
    data = resp.json()
    assert data["status"] == "queued"
    assert len(queue.pending) == 1


async def test_unknown_title_units_returns_404_and_bad_source_returns_400(
    api_app: tuple[FastAPI, InMemoryTitleRepo, FakeIngestionQueue],
) -> None:
    app, _, _ = api_app
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        not_found = await client.get("/api/v1/titles/does-not-exist/units")
        assert not_found.status_code == 404

        bad_source = await client.post(
            "/api/v1/titles/clockwork-paradox/ingest",
            json={
                "title_name": "The Clockwork Paradox",
                "media_type": "tv_show",
                "unit_order": 10001,
                "unit_label": "S01E01",
                "source_type": "pdf_magic",
                "raw_content": "text",
                "async_mode": False,
            },
        )
        assert bad_source.status_code == 400


async def test_patch_title_poster_updates_existing_title(
    api_app: tuple[FastAPI, InMemoryTitleRepo, FakeIngestionQueue],
) -> None:
    app, _, _ = api_app
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        missing = await client.patch(
            "/api/v1/titles/missing/poster",
            json={"poster_url": "/posters/missing.svg"},
        )
        assert missing.status_code == 404

        await client.post(
            "/api/v1/titles/glass-observatory/ingest",
            json={
                "title_name": "The Glass Observatory",
                "media_type": "movie",
                "unit_order": 15,
                "unit_label": "00:15:00",
                "source_type": "markdown",
                "raw_content": "Opening scene.",
            },
        )

        blank = await client.patch(
            "/api/v1/titles/glass-observatory/poster",
            json={"poster_url": "   "},
        )
        assert blank.status_code == 400

        updated = await client.patch(
            "/api/v1/titles/glass-observatory/poster",
            json={"poster_url": " /posters/glass-observatory.svg "},
        )
        assert updated.status_code == 200
        assert updated.json()["poster_url"] == "/posters/glass-observatory.svg"
