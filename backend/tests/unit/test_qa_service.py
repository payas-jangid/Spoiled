"""Unit tests for AnswerService citations, abstention, progress-isolated caching, and SSE."""

from collections.abc import AsyncIterator, Sequence
from uuid import UUID, uuid4

import pytest

from app.adapters.embeddings.mock import DeterministicFeatureHashEmbedder
from app.adapters.llm.mock import MockGroundedLLM
from app.adapters.rerankers.noop import PassThroughReranker
from app.domain.errors import NotFoundError
from app.domain.models import MediaTitle, MediaType, ProgressCursor, RetrievedChunk, StoryChunk
from app.services.qa import AnswerService
from app.services.retrieval import RetrievalService
from tests.unit.test_ingestion_service import InMemoryTitleRepo


class InMemoryCacheStore:
    def __init__(self) -> None:
        self.store: dict[str, str] = {}

    async def get(self, key: str) -> str | None:
        return self.store.get(key)

    async def set(self, key: str, value: str, ttl_seconds: int) -> None:
        self.store[key] = value


class ProgressAwareFakeChunkRepo:
    def __init__(self, chunks: list[StoryChunk]) -> None:
        self._chunks = chunks

    async def upsert_chunks(self, chunks: Sequence[StoryChunk]) -> int:
        return 0

    async def get_existing_hashes(self, title_id: UUID, unit_id: UUID) -> set[str]:
        return set()

    async def delete_unit_chunks(self, unit_id: UUID) -> int:
        return 0

    async def search_dense(
        self,
        title_id: UUID,
        query_embedding: Sequence[float],
        max_unit_order: int,
        limit: int = 20,
    ) -> list[RetrievedChunk]:
        allowed = [
            c for c in self._chunks if c.title_id == title_id and c.unit_order <= max_unit_order
        ]
        return [RetrievedChunk(chunk=c, dense_rank=i, score=0.7) for i, c in enumerate(allowed, 1)]

    async def search_sparse(
        self,
        title_id: UUID,
        query_text: str,
        max_unit_order: int,
        limit: int = 20,
    ) -> list[RetrievedChunk]:
        terms = {word.lower() for word in query_text.split() if len(word) > 2}
        matched = [
            c
            for c in self._chunks
            if c.title_id == title_id
            and c.unit_order <= max_unit_order
            and any(term in c.content.lower() for term in terms)
        ]
        return [RetrievedChunk(chunk=c, sparse_rank=i, score=0.9) for i, c in enumerate(matched, 1)]


class SpyLLM(MockGroundedLLM):
    def __init__(self) -> None:
        self.generate_calls = 0
        self.stream_calls = 0

    async def generate_text(self, system_prompt: str, user_prompt: str) -> str:
        self.generate_calls += 1
        return await super().generate_text(system_prompt, user_prompt)

    async def stream_text(self, system_prompt: str, user_prompt: str) -> AsyncIterator[str]:
        self.stream_calls += 1
        async for token in super().stream_text(system_prompt, user_prompt):
            yield token


async def _build_qa_fixture() -> tuple[AnswerService, SpyLLM, MediaTitle]:
    title_repo = InMemoryTitleRepo()
    title = await title_repo.upsert_title(
        MediaTitle(slug="winden", name="Winden", media_type=MediaType.TV_SHOW)
    )
    ep1_chunk = StoryChunk(
        title_id=title.id,
        unit_id=uuid4(),
        unit_order=10001,
        unit_label="S01E01",
        chunk_index=0,
        content="Julian is a watchmaker who repairs clocks in Signal Bay.",
        content_hash="h1",
        scene_ref="00:04:00-00:05:00",
    )
    ep2_chunk = StoryChunk(
        title_id=title.id,
        unit_id=uuid4(),
        unit_order=20001,
        unit_label="S02E01",
        chunk_index=0,
        content="Spoiler twist: Julian is actually Elena's lost brother Mateo.",
        content_hash="h2",
        scene_ref="Cipher",
    )
    retrieval = RetrievalService(
        chunk_repo=ProgressAwareFakeChunkRepo([ep1_chunk, ep2_chunk]),
        embedder=DeterministicFeatureHashEmbedder(dimension=384),
        reranker=PassThroughReranker(),
    )
    llm = SpyLLM()
    service = AnswerService(
        title_repo=title_repo,
        retrieval=retrieval,
        llm=llm,
        cache=InMemoryCacheStore(),
    )
    return service, llm, title


async def test_ask_caches_per_cursor_without_cross_episode_pollution() -> None:
    service, llm, _ = await _build_qa_fixture()

    early = await service.ask("winden", "Who is Julian?", ProgressCursor.from_episode(1, 1))
    assert early.abstained is False
    assert early.cached is False
    assert "Mateo" not in early.answer
    assert "Question:" not in early.answer
    assert [c.unit_label for c in early.citations] == ["S01E01"]
    assert llm.generate_calls == 1

    # Repeating exact same query & progress hits Redis cache without invoking LLM.
    early_cached = await service.ask("winden", "Who is Julian?", ProgressCursor.from_episode(1, 1))
    assert early_cached.cached is True
    assert early_cached.answer == early.answer
    assert llm.generate_calls == 1

    # Advancing to S02E01 MUST bypass the S01E01 cache and unlock Mateo.
    unlocked = await service.ask("winden", "Who is Julian?", ProgressCursor.from_episode(2, 1))
    assert unlocked.cached is False
    assert "Mateo" in unlocked.answer
    assert {c.unit_label for c in unlocked.citations} == {"S01E01", "S02E01"}
    assert llm.generate_calls == 2


async def test_ask_abstains_when_nothing_retrieved() -> None:
    title_repo = InMemoryTitleRepo()
    await title_repo.upsert_title(
        MediaTitle(slug="empty-show", name="Empty", media_type=MediaType.TV_SHOW)
    )
    retrieval = RetrievalService(
        chunk_repo=ProgressAwareFakeChunkRepo([]),
        embedder=DeterministicFeatureHashEmbedder(dimension=384),
        reranker=PassThroughReranker(),
    )
    llm = SpyLLM()
    service = AnswerService(
        title_repo=title_repo,
        retrieval=retrieval,
        llm=llm,
        cache=InMemoryCacheStore(),
    )

    resp = await service.ask("empty-show", "Who is the villain?", ProgressCursor.from_episode(1, 1))
    assert resp.abstained is True
    assert resp.citations == ()
    assert "S01E01" in resp.answer
    assert llm.generate_calls == 0


async def test_stream_ask_emits_tokens_citations_and_done_then_streams_cached() -> None:
    service, llm, _ = await _build_qa_fixture()
    cursor = ProgressCursor.from_episode(1, 1)

    events = [event async for event in service.stream_ask("winden", "Who is Julian?", cursor)]
    assert [e.event_type for e in events[-2:]] == ["citations", "done"]
    tokens = "".join(e.token or "" for e in events if e.event_type == "token")
    final_resp = events[-2].response
    assert final_resp is not None
    assert final_resp.cached is False
    assert tokens == final_resp.answer
    assert llm.stream_calls == 1

    # Second stream should serve from cache without hitting LLM again.
    cached_events = [
        event async for event in service.stream_ask("winden", "Who is Julian?", cursor)
    ]
    assert cached_events[-2].response is not None
    assert cached_events[-2].response.cached is True
    assert llm.stream_calls == 1


async def test_ask_unknown_title_raises_not_found() -> None:
    service, _, _ = await _build_qa_fixture()
    with pytest.raises(NotFoundError):
        await service.ask("missing-slug", "Hello?", ProgressCursor.from_episode(1, 1))
