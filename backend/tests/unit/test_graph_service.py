"""Unit tests for LLMGraphExtractor Pydantic validation and GraphService invariants."""

from collections.abc import AsyncIterator, Sequence
from uuid import UUID

import pytest

from app.adapters.llm.graph_extractor import LLMGraphExtractor
from app.adapters.llm.mock import MockGroundedLLM
from app.domain.errors import ExternalDependencyError, InvalidProgressError, NotFoundError
from app.domain.models import (
    EntityRelation,
    ExtractedEntity,
    ExtractedGraphPayload,
    ExtractedRelation,
    MediaTitle,
    MediaType,
    ProgressCursor,
    StoryEntity,
    normalize_entity_name,
)
from app.services.graph import GraphService
from tests.unit.test_ingestion_service import InMemoryTitleRepo


class StubJsonLLM:
    def __init__(self, payload: str) -> None:
        self._payload = payload

    async def generate_text(self, system_prompt: str, user_prompt: str) -> str:
        return self._payload

    async def stream_text(self, system_prompt: str, user_prompt: str) -> AsyncIterator[str]:
        yield self._payload


class LeakyFakeGraphRepo:
    """In-memory graph repo that intentionally keeps all records to test service filtering."""

    def __init__(self) -> None:
        self.entities: dict[tuple[UUID, str], StoryEntity] = {}
        self.relations: list[EntityRelation] = []

    async def upsert_entities(self, entities: Sequence[StoryEntity]) -> list[StoryEntity]:
        result: list[StoryEntity] = []
        for entity in entities:
            key = (entity.title_id, normalize_entity_name(entity.canonical_name))
            existing = self.entities.get(key)
            if existing is None:
                self.entities[key] = entity
                result.append(entity)
            else:
                merged = StoryEntity(
                    id=existing.id,
                    title_id=existing.title_id,
                    canonical_name=existing.canonical_name,
                    entity_type=existing.entity_type,
                    description=existing.description or entity.description,
                    introduced_at_unit_order=min(
                        existing.introduced_at_unit_order, entity.introduced_at_unit_order
                    ),
                    introduced_unit_label=(
                        entity.introduced_unit_label
                        if entity.introduced_at_unit_order < existing.introduced_at_unit_order
                        else existing.introduced_unit_label
                    ),
                    image_url=entity.image_url or existing.image_url,
                )
                self.entities[key] = merged
                result.append(merged)
        return result

    async def upsert_relations(self, relations: Sequence[EntityRelation]) -> int:
        self.relations.extend(relations)
        return len(relations)

    async def get_visible_graph(
        self,
        title_id: UUID,
        max_unit_order: int,
    ) -> tuple[list[StoryEntity], list[EntityRelation]]:
        # Intentionally returns ALL entities/relations to test GraphService defense-in-depth.
        return (
            [e for e in self.entities.values() if e.title_id == title_id],
            [r for r in self.relations if r.title_id == title_id],
        )


async def test_llm_graph_extractor_parses_fenced_json_and_normalizes_relations() -> None:
    fenced_json = """```json
    {
      "entities": [
        {"name": "Julian", "entity_type": "character", "description": "Watchmaker"},
        {"name": "Mateo", "entity_type": "character", "description": "Lost brother"}
      ],
      "relations": [
        {
          "source_name": "Julian",
          "target_name": "Mateo",
          "relation_type": "Secretly Is",
          "summary": "Julian is Elena's lost brother Mateo.",
          "valid_until_unit_order": null
        }
      ]
    }
    ```"""
    extractor = LLMGraphExtractor(StubJsonLLM(fenced_json))
    payload = await extractor.extract("Winden", "S02E01", "Cipher text")

    assert len(payload.entities) == 2
    assert payload.relations[0].relation_type == "secretly_is"


async def test_llm_graph_extractor_rejects_malformed_json() -> None:
    extractor = LLMGraphExtractor(StubJsonLLM("{bad json"))
    with pytest.raises(ExternalDependencyError):
        await extractor.extract("Winden", "S01E01", "Some text")


async def test_graph_service_filters_future_twists_and_valid_until_edges() -> None:
    title_repo = InMemoryTitleRepo()
    await title_repo.upsert_title(
        MediaTitle(slug="clockwork", name="Clockwork", media_type=MediaType.TV_SHOW)
    )
    graph_repo = LeakyFakeGraphRepo()
    service = GraphService(
        title_repo=title_repo,
        graph_repo=graph_repo,
        extractor=LLMGraphExtractor(MockGroundedLLM()),
    )

    s1e1 = ProgressCursor.from_episode(1, 1)
    s2e1 = ProgressCursor.from_episode(2, 1)

    await service.ingest_structured(
        slug="clockwork",
        cursor=s1e1,
        payload=ExtractedGraphPayload(
            entities=(
                ExtractedEntity("Dr. Aris Thorne", "character", "Lead researcher"),
                ExtractedEntity("Signal Bay", "location", "Coastal town"),
            ),
            relations=(
                ExtractedRelation(
                    source_name="Dr. Aris Thorne",
                    target_name="Signal Bay",
                    relation_type="protects",
                    summary="Claims he sealed the tunnel to protect Signal Bay.",
                    valid_until_unit_order=s2e1.unit_order,
                ),
            ),
        ),
    )
    await service.ingest_structured(
        slug="clockwork",
        cursor=s2e1,
        payload=ExtractedGraphPayload(
            entities=(
                ExtractedEntity("Dr. Aris Thorne", "character", "Later mention"),
                ExtractedEntity("Containment Core", "artifact", "1994 device"),
            ),
            relations=(
                ExtractedRelation(
                    source_name="Dr. Aris Thorne",
                    target_name="Containment Core",
                    relation_type="sabotaged",
                    summary="Deliberately sabotaged the containment core in 1994.",
                ),
            ),
        ),
    )

    # At S01E03: only the cover story edge is visible; Containment Core & sabotage are hidden.
    early_graph = await service.get_graph("clockwork", ProgressCursor.from_episode(1, 3))
    assert {e.canonical_name for e in early_graph.entities} == {"Dr. Aris Thorne", "Signal Bay"}
    assert [r.relation_type for r in early_graph.relations] == ["protects"]

    # At S02E01: the cover story expires (valid_until_unit_order=20001) and sabotage unlocks.
    late_graph = await service.get_graph("clockwork", s2e1)
    assert {e.canonical_name for e in late_graph.entities} == {
        "Dr. Aris Thorne",
        "Signal Bay",
        "Containment Core",
    }
    assert [r.relation_type for r in late_graph.relations] == ["sabotaged"]


async def test_graph_service_extract_and_missing_title() -> None:
    title_repo = InMemoryTitleRepo()
    await title_repo.upsert_title(
        MediaTitle(slug="demo", name="Demo", media_type=MediaType.TV_SHOW)
    )
    service = GraphService(
        title_repo=title_repo,
        graph_repo=LeakyFakeGraphRepo(),
        extractor=LLMGraphExtractor(MockGroundedLLM()),
    )

    result = await service.extract_and_store(
        slug="demo",
        cursor=ProgressCursor.from_episode(1, 1),
        raw_content="Text:\nElena Vance meets Julian at Signal Bay.",
    )
    assert result.entities_upserted >= 2

    with pytest.raises(NotFoundError):
        await service.get_graph("missing", ProgressCursor.from_episode(1, 1))

    with pytest.raises(InvalidProgressError):
        EntityRelation(
            title_id=result.title_id,
            source_entity_id=result.title_id,
            target_entity_id=result.title_id,
            relation_type="x",
            summary="bad bounds",
            revealed_at_unit_order=100,
            revealed_unit_label="Ch. 100",
            valid_until_unit_order=50,
        )
