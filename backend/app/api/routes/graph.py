"""Progress-gated character and relationship graph endpoints."""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field

from app.api.routes.cursor import resolve_progress_cursor, resolve_title_and_cursor
from app.config import Settings, get_settings
from app.container import get_graph_service, get_plot_enrichment_service, get_title_repository
from app.domain.errors import ExternalDependencyError, NotFoundError
from app.domain.ports import TitleRepository
from app.services.graph import GraphService
from app.services.plot_enrichment import PlotEnrichmentService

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
    llm_enabled: bool = False
    llm_provider: str = "mock"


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


class AddRelationRequest(BaseModel):
    """Payload to manually add a spoiler-gated directed relationship."""

    source_name: str = Field(min_length=1, max_length=128)
    target_name: str = Field(min_length=1, max_length=128)
    relation_type: str = Field(min_length=1, max_length=64)
    summary: str = Field(min_length=1, max_length=500)
    revealed_at_unit_order: int = Field(ge=1)
    revealed_unit_label: str | None = Field(default=None, max_length=32)
    valid_until_unit_order: int | None = Field(default=None, ge=1)


class PlotEnrichRequest(BaseModel):
    """Optional pasted plot text; omit to auto-fetch from Wikipedia."""

    raw_text: str | None = Field(default=None, max_length=50000)


class PlotEnrichResponseDTO(BaseModel):
    """Outcome after indexing ordered plot text and optional LLM extraction."""

    status: str
    title_slug: str
    source_title: str | None = None
    units_indexed: int
    entities_upserted: int
    relations_upserted: int
    llm_enabled: bool
    message: str


@router.get("/{slug}/graph", response_model=GraphResponseDTO)
async def get_character_graph(
    slug: str,
    unit_order: int = Query(..., ge=1),
    unit_label: str | None = Query(default=None, max_length=32),
    title_repo: TitleRepository = Depends(get_title_repository),
    graph_service: GraphService = Depends(get_graph_service),
    settings: Settings = Depends(get_settings),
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
        llm_enabled=settings.llm_provider != "mock",
        llm_provider=settings.llm_provider,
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


@router.post("/{slug}/graph/relations", response_model=GraphExtractResponseDTO)
async def add_graph_relation(
    slug: str,
    body: AddRelationRequest,
    title_repo: TitleRepository = Depends(get_title_repository),
    graph_service: GraphService = Depends(get_graph_service),
) -> GraphExtractResponseDTO:
    """Manually add a spoiler-gated directed relationship between two characters/entities."""
    cursor = await resolve_progress_cursor(
        slug, body.revealed_at_unit_order, body.revealed_unit_label, title_repo
    )
    if (
        body.valid_until_unit_order is not None
        and body.valid_until_unit_order <= cursor.unit_order
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="valid_until_unit_order must be greater than revealed_at_unit_order",
        )
    try:
        result = await graph_service.add_relation(
            slug,
            cursor,
            source_name=body.source_name,
            target_name=body.target_name,
            relation_type=body.relation_type,
            summary=body.summary,
            valid_until_unit_order=body.valid_until_unit_order,
        )
    except NotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    return GraphExtractResponseDTO(
        status="created",
        title_id=str(result.title_id),
        unit_order=result.unit_order,
        unit_label=result.unit_label,
        entities_upserted=result.entities_upserted,
        relations_upserted=result.relations_upserted,
    )


@router.post("/{slug}/graph/enrich", response_model=PlotEnrichResponseDTO)
async def enrich_graph_from_plot(
    slug: str,
    body: PlotEnrichRequest,
    service: PlotEnrichmentService = Depends(get_plot_enrichment_service),
) -> PlotEnrichResponseDTO:
    """Index ordered plot paragraphs (Wikipedia or pasted) and extract links if LLM enabled."""
    try:
        result = await service.enrich(slug, raw_text=body.raw_text)
    except NotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    return PlotEnrichResponseDTO(
        status=result.status,
        title_slug=result.title_slug,
        source_title=result.source_title,
        units_indexed=result.units_indexed,
        entities_upserted=result.entities_upserted,
        relations_upserted=result.relations_upserted,
        llm_enabled=result.llm_enabled,
        message=result.message,
    )
