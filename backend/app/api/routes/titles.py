"""Title catalog, episode/chapter progress units, and ingestion endpoints."""

from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app.container import (
    get_ingestion_queue,
    get_ingestion_service,
    get_title_repository,
)
from app.domain.errors import InvalidProgressError, UnsupportedSourceError
from app.domain.models import IngestionJob, MediaTitle, MediaType
from app.domain.ports import IngestionQueue, TitleRepository
from app.services.ingestion import IngestionService

router = APIRouter(prefix="/titles", tags=["titles"])


class TitleResponse(BaseModel):
    """Serialized MediaTitle response."""

    id: UUID
    slug: str
    name: str
    media_type: MediaType
    description: str
    created_at: datetime
    poster_url: str | None = None


class UnitResponse(BaseModel):
    """Serialized MediaUnit response for building progress selectors."""

    id: UUID
    title_id: UUID
    unit_order: int
    label: str
    name: str
    season_number: int | None = None
    episode_number: int | None = None
    chapter_number: int | None = None


class IngestRequest(BaseModel):
    """Payload to ingest an episode or chapter into Spoiled."""

    title_name: str = Field(min_length=1, max_length=256)
    media_type: MediaType
    unit_order: int = Field(ge=1)
    unit_label: str = Field(min_length=1, max_length=32)
    raw_content: str = Field(min_length=1)
    source_type: str = Field(default="markdown", min_length=1, max_length=32)
    unit_name: str = Field(default="", max_length=256)
    title_description: str = ""
    season_number: int | None = Field(default=None, ge=1)
    episode_number: int | None = Field(default=None, ge=1)
    chapter_number: int | None = Field(default=None, ge=1)
    poster_url: str | None = Field(default=None, max_length=512)
    async_mode: bool = False


class UpdatePosterRequest(BaseModel):
    """Payload to set or replace cover/poster art on an indexed title."""

    poster_url: str = Field(min_length=1, max_length=512)


def _clean_poster_url(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned or None


class IngestSyncResponse(BaseModel):
    """Response for synchronous unit ingestion."""

    status: str
    title_id: UUID
    unit_id: UUID
    unit_label: str
    total_chunks: int
    embedded_chunks: int
    skipped_duplicates: int


class IngestQueuedResponse(BaseModel):
    """Response when an ingestion job is queued on Redis Streams."""

    status: str
    job_id: UUID
    stream_id: str


@router.get("", response_model=list[TitleResponse])
async def list_titles(
    title_repo: TitleRepository = Depends(get_title_repository),
) -> list[TitleResponse]:
    """List all indexed shows, anime, books, and manga."""
    titles = await title_repo.list_titles()
    return [
        TitleResponse(
            id=t.id,
            slug=t.slug,
            name=t.name,
            media_type=t.media_type,
            description=t.description,
            created_at=t.created_at,
            poster_url=t.poster_url,
        )
        for t in titles
    ]


@router.patch("/{slug}/poster", response_model=TitleResponse)
async def update_title_poster(
    slug: str,
    body: UpdatePosterRequest,
    title_repo: TitleRepository = Depends(get_title_repository),
) -> TitleResponse:
    """Attach or update poster/cover artwork URL for an existing title."""
    title = await title_repo.get_title_by_slug(slug)
    if title is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Title '{slug}' not found",
        )
    poster_url = _clean_poster_url(body.poster_url)
    if poster_url is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="poster_url must not be empty",
        )
    updated = await title_repo.upsert_title(
        MediaTitle(
            id=title.id,
            slug=title.slug,
            name=title.name,
            media_type=title.media_type,
            description=title.description,
            created_at=title.created_at,
            poster_url=poster_url,
        )
    )
    return TitleResponse(
        id=updated.id,
        slug=updated.slug,
        name=updated.name,
        media_type=updated.media_type,
        description=updated.description,
        created_at=updated.created_at,
        poster_url=updated.poster_url,
    )


@router.get("/{slug}/units", response_model=list[UnitResponse])
async def list_title_units(
    slug: str,
    title_repo: TitleRepository = Depends(get_title_repository),
) -> list[UnitResponse]:
    """Return all ordered episodes or chapters for a title."""
    title = await title_repo.get_title_by_slug(slug)
    if title is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Title '{slug}' not found",
        )
    units = await title_repo.list_units(title.id)
    return [
        UnitResponse(
            id=u.id,
            title_id=u.title_id,
            unit_order=u.unit_order,
            label=u.label,
            name=u.name,
            season_number=u.season_number,
            episode_number=u.episode_number,
            chapter_number=u.chapter_number,
        )
        for u in units
    ]


@router.post(
    "/{slug}/ingest",
    response_model=IngestSyncResponse,
    responses={status.HTTP_202_ACCEPTED: {"model": IngestQueuedResponse}},
)
async def ingest_unit(
    slug: str,
    body: IngestRequest,
    service: IngestionService = Depends(get_ingestion_service),
    queue: IngestionQueue = Depends(get_ingestion_queue),
) -> JSONResponse | IngestSyncResponse:
    """Ingest a unit synchronously or enqueue it onto Redis Streams."""
    try:
        job = IngestionJob(
            title_slug=slug,
            title_name=body.title_name,
            media_type=body.media_type,
            unit_order=body.unit_order,
            unit_label=body.unit_label,
            raw_content=body.raw_content,
            source_type=body.source_type,
            unit_name=body.unit_name,
            title_description=body.title_description,
            season_number=body.season_number,
            episode_number=body.episode_number,
            chapter_number=body.chapter_number,
            poster_url=_clean_poster_url(body.poster_url),
        )
    except InvalidProgressError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    if body.async_mode:
        stream_id = await queue.enqueue(job)
        queued = IngestQueuedResponse(
            status="queued",
            job_id=job.job_id,
            stream_id=stream_id,
        )
        return JSONResponse(
            status_code=status.HTTP_202_ACCEPTED,
            content=queued.model_dump(mode="json"),
        )

    try:
        result = await service.ingest(job)
    except UnsupportedSourceError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    return IngestSyncResponse(
        status="completed",
        title_id=result.title_id,
        unit_id=result.unit_id,
        unit_label=result.unit_label,
        total_chunks=result.total_chunks,
        embedded_chunks=result.embedded_chunks,
        skipped_duplicates=result.skipped_duplicates,
    )
