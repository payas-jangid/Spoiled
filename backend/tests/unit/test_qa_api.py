"""Unit tests for /api/v1/titles/{slug}/ask JSON and SSE streaming endpoint."""

import json
from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.adapters.embeddings.mock import DeterministicFeatureHashEmbedder
from app.adapters.llm.mock import MockGroundedLLM
from app.adapters.rerankers.noop import PassThroughReranker
from app.container import get_answer_service, get_title_repository
from app.domain.models import MediaTitle, MediaType, MediaUnit, StoryChunk
from app.main import create_app
from app.services.qa import AnswerService
from app.services.retrieval import RetrievalService
from tests.unit.test_ingestion_service import InMemoryTitleRepo
from tests.unit.test_qa_service import InMemoryCacheStore, ProgressAwareFakeChunkRepo


@pytest.fixture
def qa_app() -> Iterator[FastAPI]:
    app = create_app()
    title_repo = InMemoryTitleRepo()
    title = MediaTitle(slug="winden", name="Winden", media_type=MediaType.TV_SHOW)
    title_repo.titles_by_slug[title.slug] = title
    ep1 = MediaUnit(
        title_id=title.id,
        unit_order=10001,
        label="S01E01",
        season_number=1,
        episode_number=1,
    )
    title_repo.units_by_key[(title.id, ep1.unit_order)] = ep1

    chunks = [
        StoryChunk(
            title_id=title.id,
            unit_id=ep1.id,
            unit_order=10001,
            unit_label="S01E01",
            chunk_index=0,
            content="Elena checks the harbor barometer when clocks freeze at 04:17.",
            content_hash="c1",
            scene_ref="00:01:05-00:01:13",
        ),
        StoryChunk(
            title_id=title.id,
            unit_id=ep1.id,
            unit_order=20001,
            unit_label="S02E01",
            chunk_index=0,
            content="Spoiler: Dr. Aris Thorne sabotaged the containment core.",
            content_hash="c2",
            scene_ref="Cipher",
        ),
    ]
    retrieval = RetrievalService(
        chunk_repo=ProgressAwareFakeChunkRepo(chunks),
        embedder=DeterministicFeatureHashEmbedder(dimension=384),
        reranker=PassThroughReranker(),
    )
    answer_service = AnswerService(
        title_repo=title_repo,
        retrieval=retrieval,
        llm=MockGroundedLLM(),
        cache=InMemoryCacheStore(),
    )
    app.dependency_overrides[get_title_repository] = lambda: title_repo
    app.dependency_overrides[get_answer_service] = lambda: answer_service
    yield app
    app.dependency_overrides.clear()


async def test_ask_json_returns_grounded_answer_and_citations(qa_app: FastAPI) -> None:
    async with AsyncClient(transport=ASGITransport(app=qa_app), base_url="http://test") as client:
        resp = await client.post(
            "/api/v1/titles/winden/ask",
            json={"query": "When did the clocks freeze?", "unit_order": 10001, "stream": False},
        )

    assert resp.status_code == 200
    body = resp.json()
    assert body["cursor_label"] == "S01E01"
    assert body["abstained"] is False
    assert "04:17" in body["answer"]
    assert "sabotaged" not in body["answer"]
    assert [c["unit_label"] for c in body["citations"]] == ["S01E01"]


async def test_ask_sse_streams_tokens_citations_and_done(qa_app: FastAPI) -> None:
    async with AsyncClient(transport=ASGITransport(app=qa_app), base_url="http://test") as client:
        resp = await client.post(
            "/api/v1/titles/winden/ask",
            json={"query": "When did the clocks freeze?", "unit_order": 10001, "stream": True},
        )

    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/event-stream")
    events: list[tuple[str, dict]] = []
    for block in resp.text.strip().split("\n\n"):
        lines = block.splitlines()
        event_name = lines[0].removeprefix("event: ").strip()
        payload = json.loads(lines[1].removeprefix("data: ").strip())
        events.append((event_name, payload))

    names = [name for name, _ in events]
    assert "token" in names
    assert names[-2:] == ["citations", "done"]
    streamed_text = "".join(data["token"] for name, data in events if name == "token")
    citations_payload = events[-2][1]
    assert streamed_text == citations_payload["answer"]
    assert [c["unit_label"] for c in citations_payload["citations"]] == ["S01E01"]


async def test_ask_unknown_title_returns_404(qa_app: FastAPI) -> None:
    async with AsyncClient(transport=ASGITransport(app=qa_app), base_url="http://test") as client:
        resp = await client.post(
            "/api/v1/titles/nonexistent/ask",
            json={"query": "Who?", "unit_order": 10001, "stream": True},
        )
    assert resp.status_code == 404
