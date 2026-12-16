"""Similar title recommendations and catalog discovery endpoints."""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel

from app.container import get_recommendation_service
from app.domain.errors import ExternalDependencyError, NotFoundError
from app.domain.models import MediaType
from app.services.recommendations import RecommendationService

router = APIRouter(tags=["recommendations"])


class SimilarTitleDTO(BaseModel):
    """Serialized spoiler-free recommendation item."""

    slug: str
    name: str
    media_type: MediaType
    description: str
    genres: list[str]
    mood_tags: list[str]
    match_reason: str
    similarity_score: float
    source: str
    in_library: bool
    external_id: str | None = None
    poster_url: str | None = None


class SimilarTitlesResponseDTO(BaseModel):
    """Response payload wrapping similar title recommendations."""

    title_slug: str
    recommendations: list[SimilarTitleDTO]


class CatalogSearchDTO(BaseModel):
    """Serialized discoverable movie/series/anime candidate."""

    external_id: str
    slug: str
    name: str
    media_type: MediaType
    description: str
    genres: list[str]
    release_year: str | None = None
    poster_url: str | None = None
    source: str


@router.get("/titles/{slug}/similar", response_model=SimilarTitlesResponseDTO)
async def list_similar_titles(
    slug: str,
    limit: int = Query(default=6, ge=1, le=20),
    service: RecommendationService = Depends(get_recommendation_service),
) -> SimilarTitlesResponseDTO:
    """Return spoiler-free similar movies, series, and books."""
    try:
        items = await service.get_similar_titles(slug, limit=limit)
    except NotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    return SimilarTitlesResponseDTO(
        title_slug=slug,
        recommendations=[
            SimilarTitleDTO(
                slug=rec.slug,
                name=rec.name,
                media_type=rec.media_type,
                description=rec.description,
                genres=list(rec.genres),
                mood_tags=list(rec.mood_tags),
                match_reason=rec.match_reason,
                similarity_score=rec.similarity_score,
                source=rec.source,
                in_library=rec.in_library,
                external_id=rec.external_id,
                poster_url=rec.poster_url,
            )
            for rec in items
        ],
    )


@router.get("/catalog/discover", response_model=list[CatalogSearchDTO])
async def discover_catalog_titles(
    q: str = Query(default="", max_length=128),
    media_type: MediaType | None = Query(default=None),
    limit: int = Query(default=8, ge=1, le=20),
    service: RecommendationService = Depends(get_recommendation_service),
) -> list[CatalogSearchDTO]:
    """Search external TMDB or offline curated catalog for movies & shows."""
    try:
        items = await service.discover_catalog(query=q, media_type=media_type, limit=limit)
    except ExternalDependencyError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc

    return [
        CatalogSearchDTO(
            external_id=item.external_id,
            slug=item.slug,
            name=item.name,
            media_type=item.media_type,
            description=item.description,
            genres=list(item.genres),
            release_year=item.release_year,
            poster_url=item.poster_url,
            source=item.source,
        )
        for item in items
    ]
