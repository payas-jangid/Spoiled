"""Progress-gated character and relationship graph endpoints."""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field

from app.api.routes.cursor import resolve_progress_cursor, resolve_title_and_cursor
from app.container import get_graph_service, get_title_repository
from app.domain.errors import ExternalDependencyError, NotFoundError
from app.domain.ports import TitleRepository
from app.services.graph import GraphService

router = APIRouter(prefix="/titles", tags=["graph"])


class EntityNodeDTO(BaseModel):
    """Serialized story entity visible at the requested progress cursor."""

    id: str
    canonical_name: str
    entity_type: str
    description: str
    introduced_at_unit_order: int
    introduced_unit_label: str
    image_url: str | None = None


class RelationEdgeDTO(BaseModel):
    """Serialized directed entity relationship visible at the requested cursor."""

    id: str
    source_entity_id: str
    target_entity_id: str
    relation_type: str
    summary: str
    revealed_at_unit_order: int
    revealed_unit_label: str
    valid_until_unit_order: int | None = None


class GraphResponseDTO(BaseModel):
    """Progress-sliced character relationship graph response."""

    title_slug: str
    cursor_label: str
    cursor_unit_order: int
    entities: list[EntityNodeDTO]
    relations: list[RelationEdgeDTO]


class GraphExtractRequest(BaseModel):
    """Request to extract and persist graph facts for a unit."""

    unit_order: int = Field(ge=1)
    unit_label: str | None = Field(default=None, max_length=32)
    raw_content: str = Field(min_length=1)


class GraphExtractResponseDTO(BaseModel):
    """Summary after extracting and persisting graph entities and edges."""

    status: str
    title_id: str
    unit_order: int
    unit_label: str
    entities_upserted: int
    relations_upserted: int


@router.get("/{slug}/graph", response_model=GraphResponseDTO)
async def get_character_graph(
    slug: str,
    unit_order: int = Query(..., ge=1),
    unit_label: str | None = Query(default=None, max_length=32),
    title_repo: TitleRepository = Depends(get_title_repository),
    graph_service: GraphService = Depends(get_graph_service),
) -> GraphResponseDTO:
    """Return entities and relationships revealed up to unit_order."""
    title, cursor = await resolve_title_and_cursor(slug, unit_order, unit_label, title_repo)
    try:
        graph = await graph_service.get_graph(slug, cursor, resolved_title=title)
    except NotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    return GraphResponseDTO(
        title_slug=graph.title_slug,
        cursor_label=graph.cursor_label,
        cursor_unit_order=graph.cursor_unit_order,
        entities=[
            EntityNodeDTO(
                id=str(e.id),
                canonical_name=e.canonical_name,
                entity_type=e.entity_type,
                description=e.description,
                introduced_at_unit_order=e.introduced_at_unit_order,
                introduced_unit_label=e.introduced_unit_label,
                image_url=e.image_url,
            )
            for e in graph.entities
        ],
        relations=[
            RelationEdgeDTO(
                id=str(r.id),
                source_entity_id=str(r.source_entity_id),
                target_entity_id=str(r.target_entity_id),
                relation_type=r.relation_type,
                summary=r.summary,
                revealed_at_unit_order=r.revealed_at_unit_order,
                revealed_unit_label=r.revealed_unit_label,
                valid_until_unit_order=r.valid_until_unit_order,
            )
            for r in graph.relations
        ],
    )


@router.post("/{slug}/graph/extract", response_model=GraphExtractResponseDTO)
async def extract_graph_facts(
    slug: str,
    body: GraphExtractRequest,
    title_repo: TitleRepository = Depends(get_title_repository),
    graph_service: GraphService = Depends(get_graph_service),
) -> GraphExtractResponseDTO:
    """Extract structured entities and relationships from text and pin them to unit_order."""
    cursor = await resolve_progress_cursor(slug, body.unit_order, body.unit_label, title_repo)
    try:
        result = await graph_service.extract_and_store(slug, cursor, body.raw_content)
    except NotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ExternalDependencyError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc

    return GraphExtractResponseDTO(
        status="extracted",
        title_id=str(result.title_id),
        unit_order=result.unit_order,
        unit_label=result.unit_label,
        entities_upserted=result.entities_upserted,
        relations_upserted=result.relations_upserted,
    )
