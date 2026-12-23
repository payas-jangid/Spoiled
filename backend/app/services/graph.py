"""Application service for progress-gated character and relationship graphs."""

from collections.abc import Sequence

from app.domain.errors import ExternalDependencyError, NotFoundError
from app.domain.models import (
    EntityRelation,
    ExtractedGraphPayload,
    ExtractedRelation,
    GraphIngestResult,
    MediaTitle,
    ProgressCursor,
    StoryEntity,
    StoryGraph,
    normalize_entity_name,
)
from app.domain.ports import GraphExtractor, GraphRepository, TitleRepository


class GraphService:
    """Queries and extracts spoiler-safe character relationship graphs."""

    def __init__(
        self,
        title_repo: TitleRepository,
        graph_repo: GraphRepository,
        extractor: GraphExtractor,
    ) -> None:
        self._title_repo = title_repo
        self._graph_repo = graph_repo
        self._extractor = extractor

    async def get_graph(
        self,
        slug: str,
        cursor: ProgressCursor,
        *,
        resolved_title: MediaTitle | None = None,
    ) -> StoryGraph:
        """Return nodes and edges strictly visible at cursor."""
        title = resolved_title
        if title is None:
            title = await self._title_repo.get_title_by_slug(slug)
        if title is None:
            raise NotFoundError(f"Title '{slug}' not found")

        raw_entities, raw_relations = await self._graph_repo.get_visible_graph(
            title_id=title.id,
            max_unit_order=cursor.unit_order,
        )

        # Defense-in-depth invariant checks on nodes and edges.
        safe_entities = [
            entity
            for entity in raw_entities
            if cursor.allows(entity.introduced_at_unit_order)
        ]
        visible_ids = {entity.id for entity in safe_entities}
        safe_relations = [
            rel
            for rel in raw_relations
            if rel.is_visible_at(cursor.unit_order)
            and rel.source_entity_id in visible_ids
            and rel.target_entity_id in visible_ids
        ]

        return StoryGraph(
            title_slug=slug,
            cursor_label=cursor.label,
            cursor_unit_order=cursor.unit_order,
            entities=tuple(safe_entities),
            relations=tuple(safe_relations),
        )

    async def ingest_structured(
        self,
        slug: str,
        cursor: ProgressCursor,
        payload: ExtractedGraphPayload,
    ) -> GraphIngestResult:
        """Persist pre-validated entities and edges pinned to cursor."""
        title = await self._title_repo.get_title_by_slug(slug)
        if title is None:
            raise NotFoundError(f"Title '{slug}' not found")

        entities_by_norm: dict[str, StoryEntity] = {}
        for item in payload.entities:
            norm = normalize_entity_name(item.name)
            if not norm:
                continue
            entities_by_norm[norm] = StoryEntity(
                title_id=title.id,
                canonical_name=item.name,
                entity_type=item.entity_type,
                description=item.description,
                introduced_at_unit_order=cursor.unit_order,
                introduced_unit_label=cursor.label,
                image_url=item.image_url,
            )

        for rel in payload.relations:
            for endpoint_name in (rel.source_name, rel.target_name):
                norm = normalize_entity_name(endpoint_name)
                if norm and norm not in entities_by_norm:
                    entities_by_norm[norm] = StoryEntity(
                        title_id=title.id,
                        canonical_name=endpoint_name,
                        entity_type="character",
                        description="",
                        introduced_at_unit_order=cursor.unit_order,
                        introduced_unit_label=cursor.label,
                    )

        stored_entities = await self._graph_repo.upsert_entities(list(entities_by_norm.values()))
        id_by_norm = {
            normalize_entity_name(entity.canonical_name): entity.id
            for entity in stored_entities
        }

        relations_to_save: list[EntityRelation] = []
        for rel in payload.relations:
            src_id = id_by_norm.get(normalize_entity_name(rel.source_name))
            tgt_id = id_by_norm.get(normalize_entity_name(rel.target_name))
            if src_id is None or tgt_id is None or src_id == tgt_id:
                continue
            relations_to_save.append(
                EntityRelation(
                    title_id=title.id,
                    source_entity_id=src_id,
                    target_entity_id=tgt_id,
                    relation_type=rel.relation_type,
                    summary=rel.summary,
                    revealed_at_unit_order=cursor.unit_order,
                    revealed_unit_label=cursor.label,
                    valid_until_unit_order=rel.valid_until_unit_order,
                )
            )

        rel_count = await self._graph_repo.upsert_relations(relations_to_save)
        return GraphIngestResult(
            title_id=title.id,
            unit_order=cursor.unit_order,
            unit_label=cursor.label,
            entities_upserted=len(stored_entities),
            relations_upserted=rel_count,
        )

    async def extract_and_store(
        self,
        slug: str,
        cursor: ProgressCursor,
        raw_content: str,
    ) -> GraphIngestResult:
        """Extract entities and relations via GraphExtractor and persist them."""
        title = await self._title_repo.get_title_by_slug(slug)
        if title is None:
            raise NotFoundError(f"Title '{slug}' not found")

        payload = await self._extractor.extract(
            title_name=title.name,
            unit_label=cursor.label,
            raw_content=raw_content,
        )
        return await self.ingest_structured(slug=slug, cursor=cursor, payload=payload)

    async def add_relation(
        self,
        slug: str,
        cursor: ProgressCursor,
        *,
        source_name: str,
        target_name: str,
        relation_type: str,
        summary: str,
        valid_until_unit_order: int | None = None,
    ) -> GraphIngestResult:
        """Create a single directed relationship pinned strictly to cursor."""
        cleaned_rel = (
            "_".join(relation_type.strip().lower().split())
            .replace("-", "_")
            .strip("_")
        ) or "related_to"
        payload = ExtractedGraphPayload(
            entities=(),
            relations=(
                ExtractedRelation(
                    source_name=source_name.strip(),
                    target_name=target_name.strip(),
                    relation_type=cleaned_rel,
                    summary=summary.strip(),
                    valid_until_unit_order=valid_until_unit_order,
                ),
            ),
        )
        return await self.ingest_structured(slug=slug, cursor=cursor, payload=payload)

    async def extract_timeline_and_store(
        self,
        slug: str,
        slices: Sequence[tuple[ProgressCursor, str]],
        *,
        known_cast: Sequence[str] = (),
    ) -> tuple[int, int, list[str]]:
        """Extract all slices in one batched call when supported, storing strictly in order."""
        title = await self._title_repo.get_title_by_slug(slug)
        if title is None:
            raise NotFoundError(f"Title '{slug}' not found")
        if not slices:
            return 0, 0, []

        ordered = sorted(slices, key=lambda item: item[0].unit_order)
        total_entities = 0
        total_relations = 0
        skipped_labels: list[str] = []

        batched_fn = getattr(self._extractor, "extract_timeline", None)
        if callable(batched_fn):
            payloads_by_label: dict[str, ExtractedGraphPayload] = await batched_fn(
                title_name=title.name,
                slices=[(cursor.label, text) for cursor, text in ordered],
                known_cast=known_cast,
            )
            for cursor, _ in ordered:
                payload = payloads_by_label.get(cursor.label)
                if payload is None or (not payload.entities and not payload.relations):
                    skipped_labels.append(cursor.label)
                    continue
                res = await self.ingest_structured(slug=slug, cursor=cursor, payload=payload)
                total_entities += res.entities_upserted
                total_relations += res.relations_upserted
            return total_entities, total_relations, skipped_labels

        cast_hint = (
            "Only extract characters and relationships actually mentioned in the text below. "
            "When a character matches one of these existing cast names, reuse the exact name "
            f"to preserve their portrait: {', '.join(known_cast)}.\n\n"
            if known_cast
            else ""
        )
        for cursor, text in ordered:
            try:
                res = await self.extract_and_store(
                    slug=slug,
                    cursor=cursor,
                    raw_content=f"{cast_hint}{text}",
                )
                total_entities += res.entities_upserted
                total_relations += res.relations_upserted
            except ExternalDependencyError:
                skipped_labels.append(cursor.label)
        return total_entities, total_relations, skipped_labels
