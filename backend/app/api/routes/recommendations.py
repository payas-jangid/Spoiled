"""Similar title recommendations and catalog discovery endpoints."""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field

from app.container import get_catalog_import_service, get_recommendation_service
from app.domain.errors import ExternalDependencyError, NotFoundError
from app.domain.models import MediaType
from app.services.catalog_import import CatalogImportService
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


class CatalogImportRequestDTO(BaseModel):
    """Payload to import a catalog title with full checkpoints/episodes and cast."""

    external_id: str = Field(default="", max_length=64)
    slug: str = Field(min_length=1, max_length=128)
    name: str = Field(min_length=1, max_length=256)
    media_type: MediaType
    description: str = ""
    genres: list[str] = Field(default_factory=list)
    poster_url: str | None = Field(default=None, max_length=512)


class CatalogImportResponseDTO(BaseModel):
    """Summary returned after one-click catalog import."""

    title_slug: str
    title_name: str
    media_type: MediaType
    poster_url: str | None = None
    units_imported: int
    characters_imported: int
    first_unit_order: int
    first_unit_label: str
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


@router.post("/catalog/import", response_model=CatalogImportResponseDTO)
async def import_catalog_title(
    body: CatalogImportRequestDTO,
    service: CatalogImportService = Depends(get_catalog_import_service),
) -> CatalogImportResponseDTO:
    """Import a movie or series with runtime checkpoints/episodes and cast portraits."""
    result = await service.import_title(
        external_id=body.external_id,
        slug=body.slug,
        name=body.name,
        media_type=body.media_type,
        description=body.description,
        genres=tuple(body.genres),
        poster_url=body.poster_url,
    )
    return CatalogImportResponseDTO(
        title_slug=result.title_slug,
        title_name=result.title_name,
        media_type=result.media_type,
        poster_url=result.poster_url,
        units_imported=result.units_imported,
        characters_imported=result.characters_imported,
        first_unit_order=result.first_unit_order,
        first_unit_label=result.first_unit_label,
        source=result.source,
    )
