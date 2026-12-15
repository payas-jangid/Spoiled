"""Spoiler-safe Q&A endpoints supporting SSE streaming and JSON responses."""

import json
from collections.abc import AsyncIterator

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.container import get_answer_service, get_title_repository
from app.domain.errors import InvalidProgressError, NotFoundError
from app.domain.models import AnswerResponse, ProgressCursor
from app.domain.ports import TitleRepository
from app.services.qa import AnswerService

router = APIRouter(prefix="/titles", tags=["qa"])


class AskRequest(BaseModel):
    """Query payload scoped to a user's current progress cursor."""

    query: str = Field(min_length=1, max_length=1000)
    unit_order: int = Field(ge=1)
    unit_label: str | None = Field(default=None, max_length=32)
    top_k: int = Field(default=5, ge=1, le=15)
    stream: bool = True


class CitationDTO(BaseModel):
    """Serialized citation card referencing a story chunk."""

    chunk_id: str
    unit_order: int
    unit_label: str
    excerpt: str
    score: float
    scene_ref: str | None = None


class AskResponseDTO(BaseModel):
    """JSON response for non-streaming Q&A requests."""

    title_slug: str
    cursor_label: str
    cursor_unit_order: int
    answer: str
    abstained: bool
    cached: bool
    citations: list[CitationDTO]


def _to_dto(response: AnswerResponse) -> AskResponseDTO:
    return AskResponseDTO(
        title_slug=response.title_slug,
        cursor_label=response.cursor_label,
        cursor_unit_order=response.cursor_unit_order,
        answer=response.answer,
        abstained=response.abstained,
        cached=response.cached,
        citations=[
            CitationDTO(
                chunk_id=str(c.chunk_id),
                unit_order=c.unit_order,
                unit_label=c.unit_label,
                excerpt=c.excerpt,
                score=c.score,
                scene_ref=c.scene_ref,
            )
            for c in response.citations
        ],
    )


def _format_sse(event_name: str, data: dict) -> str:
    return f"event: {event_name}\ndata: {json.dumps(data, separators=(',', ':'))}\n\n"


async def _resolve_cursor(
    slug: str,
    unit_order: int,
    unit_label: str | None,
    title_repo: TitleRepository,
) -> ProgressCursor:
    title = await title_repo.get_title_by_slug(slug)
    if title is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Title '{slug}' not found",
        )

    resolved_label = unit_label
    if not resolved_label:
        units = await title_repo.list_units(title.id)
        matching = next((u for u in units if u.unit_order == unit_order), None)
        resolved_label = matching.label if matching is not None else f"Unit {unit_order}"

    try:
        return ProgressCursor(unit_order=unit_order, label=resolved_label)
    except InvalidProgressError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post(
    "/{slug}/ask",
    response_model=AskResponseDTO,
)
async def ask_question(
    slug: str,
    body: AskRequest,
    title_repo: TitleRepository = Depends(get_title_repository),
    answer_service: AnswerService = Depends(get_answer_service),
) -> StreamingResponse | AskResponseDTO:
    """Answer a question strictly within the user's progress cursor (SSE or JSON)."""
    cursor = await _resolve_cursor(slug, body.unit_order, body.unit_label, title_repo)

    if not body.stream:
        try:
            response = await answer_service.ask(slug, body.query, cursor, top_k=body.top_k)
        except NotFoundError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        return _to_dto(response)

    async def _event_stream() -> AsyncIterator[str]:
        async for event in answer_service.stream_ask(
            slug, body.query, cursor, top_k=body.top_k
        ):
            if event.event_type == "token" and event.token is not None:
                yield _format_sse("token", {"token": event.token})
            elif event.event_type == "citations" and event.response is not None:
                yield _format_sse("citations", _to_dto(event.response).model_dump())
            elif event.event_type == "done":
                yield _format_sse("done", {})

    return StreamingResponse(
        _event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )
