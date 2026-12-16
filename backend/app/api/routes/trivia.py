"""Progress-gated Trivia & Easter Eggs API endpoints."""

from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field

from app.api.routes.cursor import resolve_progress_cursor, resolve_title_and_cursor
from app.container import get_title_repository, get_trivia_service
from app.domain.errors import NotFoundError
from app.domain.models import StoryTrivia, TriviaCategory
from app.domain.ports import TitleRepository
from app.services.trivia import TriviaService

router = APIRouter(prefix="/titles", tags=["trivia"])


class StoryTriviaDTO(BaseModel):
    """Serialized progress-gated trivia card."""

    id: UUID
    title_id: UUID
    category: TriviaCategory
    prompt: str
    fact: str
    revealed_at_unit_order: int
    revealed_unit_label: str
    scene_ref: str | None = None
    author: str
    created_at: datetime


class TriviaFeedDTO(BaseModel):
    """Progress-sliced trivia feed including hidden future spoiler count."""

    title_slug: str
    cursor_label: str
    cursor_unit_order: int
    items: list[StoryTriviaDTO]
    locked_count: int


class CreateTriviaRequest(BaseModel):
    """Payload to submit a new spoiler-tagged trivia nugget or quiz card."""

    category: TriviaCategory = TriviaCategory.PRODUCTION
    prompt: str = Field(min_length=3, max_length=256)
    fact: str = Field(min_length=3, max_length=2000)
    revealed_at_unit_order: int = Field(ge=1)
    revealed_unit_label: str | None = Field(default=None, max_length=32)
    scene_ref: str | None = Field(default=None, max_length=128)
    author: str = Field(default="Spoiled Community", min_length=1, max_length=128)


def _to_dto(item: StoryTrivia) -> StoryTriviaDTO:
    return StoryTriviaDTO(
        id=item.id,
        title_id=item.title_id,
        category=item.category,
        prompt=item.prompt,
        fact=item.fact,
        revealed_at_unit_order=item.revealed_at_unit_order,
        revealed_unit_label=item.revealed_unit_label,
        scene_ref=item.scene_ref,
        author=item.author,
        created_at=item.created_at,
    )


@router.get("/{slug}/trivia", response_model=TriviaFeedDTO)
async def list_title_trivia(
    slug: str,
    unit_order: int = Query(..., ge=1),
    unit_label: str | None = Query(default=None, max_length=32),
    title_repo: TitleRepository = Depends(get_title_repository),
    trivia_service: TriviaService = Depends(get_trivia_service),
) -> TriviaFeedDTO:
    """Return spoiler-safe trivia up to unit_order plus count of locked future trivia."""
    title, cursor = await resolve_title_and_cursor(slug, unit_order, unit_label, title_repo)
    try:
        feed = await trivia_service.list_trivia(slug, cursor, resolved_title=title)
    except NotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    return TriviaFeedDTO(
        title_slug=feed.title_slug,
        cursor_label=feed.cursor_label,
        cursor_unit_order=feed.cursor_unit_order,
        items=[_to_dto(item) for item in feed.items],
        locked_count=feed.locked_count,
    )


@router.post(
    "/{slug}/trivia",
    response_model=StoryTriviaDTO,
    status_code=status.HTTP_201_CREATED,
)
async def add_title_trivia(
    slug: str,
    body: CreateTriviaRequest,
    title_repo: TitleRepository = Depends(get_title_repository),
    trivia_service: TriviaService = Depends(get_trivia_service),
) -> StoryTriviaDTO:
    """Add a spoiler-tagged trivia nugget pinned to revealed_at_unit_order."""
    cursor = await resolve_progress_cursor(
        slug,
        body.revealed_at_unit_order,
        body.revealed_unit_label,
        title_repo,
    )
    try:
        saved = await trivia_service.add_trivia(
            title_slug=slug,
            cursor=cursor,
            category=body.category,
            prompt=body.prompt,
            fact=body.fact,
            scene_ref=body.scene_ref,
            author=body.author,
        )
    except NotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return _to_dto(saved)
