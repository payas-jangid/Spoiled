"""Spoiler-safe Q&A orchestration service with grounding, abstention, caching, and SSE."""

import hashlib
import json
import time
from collections.abc import AsyncIterator
from uuid import UUID

from app.domain.errors import NotFoundError
from app.domain.models import (
    AnswerResponse,
    AnswerStreamEvent,
    Citation,
    ProgressCursor,
    RetrievedChunk,
)
from app.domain.ports import CacheStore, LLMProvider, MetricsRecorder, TitleRepository
from app.services.metrics import NoOpMetricsRecorder
from app.services.retrieval import RetrievalService

SYSTEM_PROMPT_TEMPLATE = (
    "You are Spoiled, a strict spoiler-free story companion. "
    "Answer the user's question using ONLY the provided excerpts from '{title_name}' "
    "up to progress {cursor_label}. "
    "Do NOT extrapolate or reveal events beyond {cursor_label}. "
    "Cite unit labels inline like [{cursor_label}] when stating facts. "
    "If the provided excerpts do not contain the answer, clearly state that it has not "
    "been revealed up to {cursor_label}."
)


def _normalize_query(query: str) -> str:
    return " ".join(query.lower().split())


def build_qa_cache_key(title_slug: str, unit_order: int, query: str) -> str:
    """Build a progress-isolated Redis cache key for Q&A responses."""
    digest = hashlib.sha256(_normalize_query(query).encode()).hexdigest()[:24]
    return f"spoiled:qa:v1:{title_slug}:{unit_order}:{digest}"


def _serialize_answer(response: AnswerResponse) -> str:
    return json.dumps(
        {
            "title_slug": response.title_slug,
            "cursor_label": response.cursor_label,
            "cursor_unit_order": response.cursor_unit_order,
            "answer": response.answer,
            "abstained": response.abstained,
            "citations": [
                {
                    "chunk_id": str(c.chunk_id),
                    "unit_order": c.unit_order,
                    "unit_label": c.unit_label,
                    "excerpt": c.excerpt,
                    "score": c.score,
                    "scene_ref": c.scene_ref,
                }
                for c in response.citations
            ],
        },
        separators=(",", ":"),
    )


def _deserialize_answer(raw: str) -> AnswerResponse:
    data = json.loads(raw)
    return AnswerResponse(
        title_slug=data["title_slug"],
        cursor_label=data["cursor_label"],
        cursor_unit_order=int(data["cursor_unit_order"]),
        answer=data["answer"],
        abstained=bool(data["abstained"]),
        cached=True,
        citations=tuple(
            Citation(
                chunk_id=UUID(item["chunk_id"]),
                unit_order=int(item["unit_order"]),
                unit_label=item["unit_label"],
                excerpt=item["excerpt"],
                score=float(item["score"]),
                scene_ref=item.get("scene_ref"),
            )
            for item in data.get("citations", [])
        ),
    )


def _format_user_prompt(query: str, chunks: list[RetrievedChunk]) -> str:
    blocks: list[str] = []
    for idx, item in enumerate(chunks, start=1):
        scene = f" | {item.chunk.scene_ref}" if item.chunk.scene_ref else ""
        blocks.append(f"[EXCERPT {idx} | {item.chunk.unit_label}{scene}]\n{item.chunk.content}")
    context = "\n\n".join(blocks)
    return f"Story Excerpts:\n{context}\n\nQuestion: {query}"


def _build_citations(chunks: list[RetrievedChunk]) -> tuple[Citation, ...]:
    citations: list[Citation] = []
    for item in chunks:
        excerpt = " ".join(item.chunk.content.split())
        if len(excerpt) > 200:
            excerpt = f"{excerpt[:197].rstrip()}..."
        citations.append(
            Citation(
                chunk_id=item.chunk.id,
                unit_order=item.chunk.unit_order,
                unit_label=item.chunk.unit_label,
                excerpt=excerpt,
                score=round(item.score, 6),
                scene_ref=item.chunk.scene_ref,
            )
        )
    return tuple(citations)


class AnswerService:
    """Answers story questions strictly within ProgressCursor bounds."""

    def __init__(
        self,
        title_repo: TitleRepository,
        retrieval: RetrievalService,
        llm: LLMProvider,
        cache: CacheStore,
        cache_ttl_seconds: int = 300,
        metrics: MetricsRecorder | None = None,
    ) -> None:
        self._title_repo = title_repo
        self._retrieval = retrieval
        self._llm = llm
        self._cache = cache
        self._cache_ttl_seconds = cache_ttl_seconds
        self._metrics = metrics or NoOpMetricsRecorder()

    async def _resolve_context(
        self,
        slug: str,
        query: str,
        cursor: ProgressCursor,
        top_k: int,
    ) -> tuple[str, ProgressCursor, str, list[RetrievedChunk], AnswerResponse | None]:
        cache_key = build_qa_cache_key(slug, cursor.unit_order, query)
        cached_raw = await self._cache.get(cache_key)
        if cached_raw is not None:
            cached = _deserialize_answer(cached_raw)
            return slug, cursor, cache_key, [], cached

        title = await self._title_repo.get_title_by_slug(slug)
        if title is None:
            raise NotFoundError(f"Title '{slug}' not found")

        resolved_cursor = cursor
        if cursor.label == f"Unit {cursor.unit_order}":
            units = await self._title_repo.list_units(title.id)
            matching = next((u for u in units if u.unit_order == cursor.unit_order), None)
            if matching is not None:
                resolved_cursor = ProgressCursor(
                    unit_order=cursor.unit_order,
                    label=matching.label,
                )

        chunks = await self._retrieval.retrieve(
            title_id=title.id,
            query=query,
            cursor=resolved_cursor,
            top_k=top_k,
        )
        return title.name, resolved_cursor, cache_key, chunks, None

    def _abstention_response(self, slug: str, cursor: ProgressCursor) -> AnswerResponse:
        return AnswerResponse(
            title_slug=slug,
            cursor_label=cursor.label,
            cursor_unit_order=cursor.unit_order,
            answer=(
                f"Nothing revealed up to {cursor.label} answers this yet—keep watching or "
                "reading to unlock later episodes or chapters."
            ),
            abstained=True,
            cached=False,
            citations=(),
        )

    async def ask(
        self,
        slug: str,
        query: str,
        cursor: ProgressCursor,
        *,
        top_k: int = 5,
    ) -> AnswerResponse:
        """Generate a complete grounded, spoiler-safe answer."""
        title_name, resolved_cursor, cache_key, chunks, cached_resp = await self._resolve_context(
            slug, query, cursor, top_k
        )
        if cached_resp is not None:
            self._metrics.record_qa_outcome("cache_hit")
            return cached_resp

        if not chunks:
            response = self._abstention_response(slug, resolved_cursor)
            await self._cache.set(cache_key, _serialize_answer(response), self._cache_ttl_seconds)
            self._metrics.record_qa_outcome("abstained")
            return response

        system_prompt = SYSTEM_PROMPT_TEMPLATE.format(
            title_name=title_name,
            cursor_label=resolved_cursor.label,
        )
        user_prompt = _format_user_prompt(query, chunks)
        try:
            answer_text = await self._llm.generate_text(system_prompt, user_prompt)
        except Exception:
            self._metrics.record_llm_error(type(self._llm).__name__)
            raise

        response = AnswerResponse(
            title_slug=slug,
            cursor_label=resolved_cursor.label,
            cursor_unit_order=resolved_cursor.unit_order,
            answer=answer_text,
            abstained=False,
            cached=False,
            citations=_build_citations(chunks),
        )
        await self._cache.set(cache_key, _serialize_answer(response), self._cache_ttl_seconds)
        self._metrics.record_qa_outcome("generated")
        return response

    async def stream_ask(
        self,
        slug: str,
        query: str,
        cursor: ProgressCursor,
        *,
        top_k: int = 5,
    ) -> AsyncIterator[AnswerStreamEvent]:
        """Stream tokens followed by verified citation metadata and done signal."""
        start = time.perf_counter()
        title_name, resolved_cursor, cache_key, chunks, cached_resp = await self._resolve_context(
            slug, query, cursor, top_k
        )
        if cached_resp is not None:
            self._metrics.record_qa_outcome("cache_hit")
            words = cached_resp.answer.split(" ")
            first = True
            for idx, word in enumerate(words):
                suffix = " " if idx < len(words) - 1 else ""
                if first:
                    self._metrics.record_ttft(time.perf_counter() - start)
                    first = False
                yield AnswerStreamEvent(event_type="token", token=f"{word}{suffix}")
            yield AnswerStreamEvent(event_type="citations", response=cached_resp)
            yield AnswerStreamEvent(event_type="done")
            return

        if not chunks:
            abstained_resp = self._abstention_response(slug, resolved_cursor)
            await self._cache.set(
                cache_key, _serialize_answer(abstained_resp), self._cache_ttl_seconds
            )
            self._metrics.record_qa_outcome("abstained")
            self._metrics.record_ttft(time.perf_counter() - start)
            yield AnswerStreamEvent(event_type="token", token=abstained_resp.answer)
            yield AnswerStreamEvent(event_type="citations", response=abstained_resp)
            yield AnswerStreamEvent(event_type="done")
            return

        system_prompt = SYSTEM_PROMPT_TEMPLATE.format(
            title_name=title_name,
            cursor_label=resolved_cursor.label,
        )
        user_prompt = _format_user_prompt(query, chunks)
        collected: list[str] = []
        first = True
        try:
            async for token in self._llm.stream_text(system_prompt, user_prompt):
                if first:
                    self._metrics.record_ttft(time.perf_counter() - start)
                    first = False
                collected.append(token)
                yield AnswerStreamEvent(event_type="token", token=token)
        except Exception:
            self._metrics.record_llm_error(type(self._llm).__name__)
            raise

        response = AnswerResponse(
            title_slug=slug,
            cursor_label=resolved_cursor.label,
            cursor_unit_order=resolved_cursor.unit_order,
            answer="".join(collected),
            abstained=False,
            cached=False,
            citations=_build_citations(chunks),
        )
        await self._cache.set(cache_key, _serialize_answer(response), self._cache_ttl_seconds)
        self._metrics.record_qa_outcome("generated")
        yield AnswerStreamEvent(event_type="citations", response=response)
        yield AnswerStreamEvent(event_type="done")
