"""Unit tests for /api/v1/titles/{slug}/graph and /graph/extract endpoints."""

from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.adapters.llm.graph_extractor import LLMGraphExtractor
from app.adapters.llm.mock import MockGroundedLLM
from app.container import get_graph_service, get_title_repository
from app.domain.models import (
    ExtractedEntity,
    ExtractedGraphPayload,
    ExtractedRelation,
    MediaTitle,
    MediaType,
    MediaUnit,
    ProgressCursor,
)
from app.main import create_app
from app.services.graph import GraphService
from tests.unit.test_graph_service import LeakyFakeGraphRepo
from tests.unit.test_ingestion_service import InMemoryTitleRepo


@pytest.fixture
def graph_app() -> Iterator[tuple[FastAPI, GraphService]]:
    app = create_app()
    title_repo = InMemoryTitleRepo()
    title = MediaTitle(slug="clockwork", name="The Clockwork Paradox", media_type=MediaType.TV_SHOW)
    title_repo.titles_by_slug[title.slug] = title
    for season, ep, label in [(1, 1, "S01E01"), (2, 1, "S02E01")]:
        unit = MediaUnit(
            title_id=title.id,
            unit_order=(season * 10_000) + ep,
            label=label,
            season_number=season,
            episode_number=ep,
        )
        title_repo.units_by_key[(title.id, unit.unit_order)] = unit

    service = GraphService(
        title_repo=title_repo,
        graph_repo=LeakyFakeGraphRepo(),
        extractor=LLMGraphExtractor(MockGroundedLLM()),
    )
    app.dependency_overrides[get_title_repository] = lambda: title_repo
    app.dependency_overrides[get_graph_service] = lambda: service
    yield app, service
    app.dependency_overrides.clear()


async def test_get_graph_respects_progress_boundary(
    graph_app: tuple[FastAPI, GraphService],
) -> None:
    app, service = graph_app
    await service.ingest_structured(
        slug="clockwork",
        cursor=ProgressCursor.from_episode(1, 1),
        payload=ExtractedGraphPayload(
            entities=(
                ExtractedEntity("Elena Vance", image_url="/characters/elena-vance.svg"),
                ExtractedEntity("Julian"),
            ),
            relations=(
                ExtractedRelation(
                    "Julian",
                    "Elena Vance",
                    "gives_regulator",
                    "Hands Elena a cracked brass regulator.",
                ),
            ),
        ),
    )
    await service.ingest_structured(
        slug="clockwork",
        cursor=ProgressCursor.from_episode(2, 1),
        payload=ExtractedGraphPayload(
            entities=(ExtractedEntity("Mateo"),),
            relations=(
                ExtractedRelation("Julian", "Mateo", "secretly_is", "Julian is Mateo."),
            ),
        ),
    )

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        early = await client.get("/api/v1/titles/clockwork/graph?unit_order=10001")
        late = await client.get("/api/v1/titles/clockwork/graph?unit_order=20001")

    assert early.status_code == 200
    early_data = early.json()
    assert early_data["cursor_label"] == "S01E01"
    assert {e["canonical_name"] for e in early_data["entities"]} == {"Elena Vance", "Julian"}
    elena = next(e for e in early_data["entities"] if e["canonical_name"] == "Elena Vance")
    assert elena["image_url"] == "/characters/elena-vance.svg"
    assert len(early_data["relations"]) == 1

    assert late.status_code == 200
    late_data = late.json()
    assert late_data["cursor_label"] == "S02E01"
    assert {e["canonical_name"] for e in late_data["entities"]} == {
        "Elena Vance",
        "Julian",
        "Mateo",
    }
    assert {r["relation_type"] for r in late_data["relations"]} == {
        "gives_regulator",
        "secretly_is",
    }


async def test_extract_endpoint_and_404_handling(graph_app: tuple[FastAPI, GraphService]) -> None:
    app, _ = graph_app
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        missing = await client.get("/api/v1/titles/unknown/graph?unit_order=10001")
        assert missing.status_code == 404

        extract_resp = await client.post(
            "/api/v1/titles/clockwork/graph/extract",
            json={
                "unit_order": 10001,
                "raw_content": "Elena Vance meets Julian at Signal Bay.",
            },
        )
        assert extract_resp.status_code == 200
        assert extract_resp.json()["status"] == "extracted"
        assert extract_resp.json()["entities_upserted"] >= 2
