"""Unit tests for Wikipedia plot parsing, PlotEnrichmentService, Gemini defaults, and link API."""

from typing import Any

from httpx import ASGITransport, AsyncClient

from app.adapters.ingest.registry import default_source_adapters
from app.adapters.llm.factory import build_llm_provider
from app.adapters.llm.graph_extractor import LLMGraphExtractor
from app.adapters.llm.mock import MockGroundedLLM
from app.adapters.metadata.wikipedia import extract_plot_paragraphs
from app.config import Settings
from app.container import (
    get_graph_service,
    get_plot_enrichment_service,
    get_title_repository,
)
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
from app.services.ingestion import IngestionService
from app.services.plot_enrichment import (
    PlotEnrichmentService,
    distribute_paragraphs_across_units,
)
from tests.unit.test_graph_service import LeakyFakeGraphRepo
from tests.unit.test_ingestion_service import InMemoryChunkRepo, InMemoryTitleRepo, SpyEmbedder


class StubPlotFetcher:
    def __init__(self, title: str | None, paragraphs: list[str]) -> None:
        self._title = title
        self._paragraphs = paragraphs

    async def fetch_plot_paragraphs(
        self, title_name: str, media_type: MediaType, year_hint: str | None = None
    ) -> tuple[str | None, list[str]]:
        return self._title, self._paragraphs


class StubGraphExtractor:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []

    async def extract(
        self, title_name: str, unit_label: str, raw_content: str
    ) -> ExtractedGraphPayload:
        self.calls.append((unit_label, raw_content))
        return ExtractedGraphPayload(
            entities=(
                ExtractedEntity("Andrew", "character", f"Seen in {unit_label}"),
                ExtractedEntity("Fletcher", "character", "Strict conductor"),
            ),
            relations=(
                ExtractedRelation(
                    "Fletcher",
                    "Andrew",
                    "mentors",
                    f"Pushes Andrew during {unit_label}.",
                ),
            ),
        )


def test_extract_plot_paragraphs_isolates_plot_section() -> None:
    article = """
Whiplash is a 2014 film.

== Plot ==
Andrew Neiman is a first-year jazz drumming student at Shaffer Conservatory in New York.
Terence Fletcher invites Andrew to audition for his elite studio band after hearing him practice.

=== Reception ===
Critics praised the performances.

== Cast ==
Miles Teller as Andrew Neiman.
"""
    paragraphs = extract_plot_paragraphs(article)
    assert len(paragraphs) == 2
    assert "Andrew Neiman" in paragraphs[0]
    assert "Terence Fletcher" in paragraphs[1]
    assert all("Critics" not in p for p in paragraphs)
    assert all("Miles Teller" not in p for p in paragraphs)


def test_distribute_paragraphs_maps_chronologically() -> None:
    title = MediaTitle(slug="whiplash-2014", name="Whiplash", media_type=MediaType.MOVIE)
    units = [
        MediaUnit(title_id=title.id, unit_order=15, label="00:15:00", name="Opening"),
        MediaUnit(title_id=title.id, unit_order=45, label="00:45:00", name="Mid"),
        MediaUnit(title_id=title.id, unit_order=90, label="01:30:00", name="End"),
    ]
    spread = distribute_paragraphs_across_units(["Para 1", "Para 2"], units)
    assert [(u.label, txt) for u, txt in spread] == [
        ("00:15:00", "Para 1"),
        ("01:30:00", "Para 2"),
    ]

    packed = distribute_paragraphs_across_units(["P1", "P2", "P3", "P4"], units)
    assert [u.label for u, _ in packed] == ["00:15:00", "00:45:00", "01:30:00"]
    assert "P1" in packed[0][1]
    assert "P4" in packed[-1][1]


def test_gemini_factory_maps_default_model_to_gemini_flash() -> None:
    settings = Settings(llm_provider="gemini", llm_api_key="test-gemini-key")
    llm: Any = build_llm_provider(settings)
    assert llm._model == "gemini-2.5-flash"
    assert "generativelanguage.googleapis.com" in llm._api_url


async def test_plot_enrichment_handles_no_llm_and_with_llm() -> None:
    title_repo = InMemoryTitleRepo()
    title = MediaTitle(slug="whiplash-2014", name="Whiplash", media_type=MediaType.MOVIE)
    title_repo.titles_by_slug[title.slug] = title
    for minute, label in [(15, "00:15:00"), (60, "01:00:00"), (107, "01:47:00")]:
        unit = MediaUnit(title_id=title.id, unit_order=minute, label=label)
        title_repo.units_by_key[(title.id, minute)] = unit

    ingestion_svc = IngestionService(
        title_repo=title_repo,
        chunk_repo=InMemoryChunkRepo(),
        embedder=SpyEmbedder(),
        source_adapters=default_source_adapters(),
    )
    stub_extractor = StubGraphExtractor()
    graph_svc = GraphService(
        title_repo=title_repo,
        graph_repo=LeakyFakeGraphRepo(),
        extractor=stub_extractor,
    )
    # Seed existing TMDB cast member to confirm cast hint preserves name.
    await graph_svc.ingest_structured(
        "whiplash-2014",
        ProgressCursor(unit_order=15, label="Cast"),
        ExtractedGraphPayload(
            entities=(
                ExtractedEntity(
                    "Andrew",
                    "character",
                    "Portrayed by Miles Teller.",
                    image_url="https://image.tmdb.org/t/p/w185/miles.jpg",
                ),
            ),
        ),
    )

    fetcher = StubPlotFetcher(
        "Whiplash (2014 film)",
        ["Andrew practices drums at Shaffer.", "Fletcher conducts Carnegie Hall."],
    )

    # Without LLM key: indexes plot for Q&A and returns honest needs_llm status.
    no_llm = PlotEnrichmentService(
        title_repo=title_repo,
        ingestion_service=ingestion_svc,
        graph_service=graph_svc,
        plot_fetcher=fetcher,
        llm_enabled=False,
    )
    res_no_llm = await no_llm.enrich("whiplash-2014")
    assert res_no_llm.status == "plot_indexed_needs_llm"
    assert res_no_llm.units_indexed == 2
    assert res_no_llm.relations_upserted == 0

    # With LLM enabled: passes cast hint and builds spoiler-gated links per slice.
    with_llm = PlotEnrichmentService(
        title_repo=title_repo,
        ingestion_service=ingestion_svc,
        graph_service=graph_svc,
        plot_fetcher=fetcher,
        llm_enabled=True,
        llm_provider_name="gemini",
    )
    res_llm = await with_llm.enrich("whiplash-2014")
    assert res_llm.status == "enriched"
    assert res_llm.relations_upserted == 2
    assert "Andrew" in stub_extractor.calls[0][1]


async def test_add_relation_and_enrich_http_endpoints() -> None:
    title_repo = InMemoryTitleRepo()
    title = MediaTitle(slug="whiplash-2014", name="Whiplash", media_type=MediaType.MOVIE)
    title_repo.titles_by_slug[title.slug] = title
    title_repo.units_by_key[(title.id, 15)] = MediaUnit(
        title_id=title.id, unit_order=15, label="00:15:00"
    )
    title_repo.units_by_key[(title.id, 45)] = MediaUnit(
        title_id=title.id, unit_order=45, label="00:45:00"
    )

    graph_svc = GraphService(
        title_repo=title_repo,
        graph_repo=LeakyFakeGraphRepo(),
        extractor=LLMGraphExtractor(MockGroundedLLM()),
    )
    ingestion_svc = IngestionService(
        title_repo=title_repo,
        chunk_repo=InMemoryChunkRepo(),
        embedder=SpyEmbedder(),
        source_adapters=default_source_adapters(),
    )
    enrich_svc = PlotEnrichmentService(
        title_repo=title_repo,
        ingestion_service=ingestion_svc,
        graph_service=graph_svc,
        plot_fetcher=StubPlotFetcher(None, []),
        llm_enabled=False,
    )

    app = create_app()
    app.dependency_overrides[get_title_repository] = lambda: title_repo
    app.dependency_overrides[get_graph_service] = lambda: graph_svc
    app.dependency_overrides[get_plot_enrichment_service] = lambda: enrich_svc

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        add_resp = await client.post(
            "/api/v1/titles/whiplash-2014/graph/relations",
            json={
                "source_name": "Fletcher",
                "target_name": "Andrew",
                "relation_type": "mentors brutally",
                "summary": "Fletcher pushes Andrew past his limits.",
                "revealed_at_unit_order": 45,
                "revealed_unit_label": "00:45:00",
            },
        )
        assert add_resp.status_code == 200
        assert add_resp.json()["relations_upserted"] == 1

        early = await client.get("/api/v1/titles/whiplash-2014/graph?unit_order=15")
        assert early.status_code == 200
        assert early.json()["relations"] == []

        unlocked = await client.get("/api/v1/titles/whiplash-2014/graph?unit_order=45")
        assert unlocked.status_code == 200
        assert unlocked.json()["relations"][0]["relation_type"] == "mentors_brutally"

        bad_bounds = await client.post(
            "/api/v1/titles/whiplash-2014/graph/relations",
            json={
                "source_name": "Fletcher",
                "target_name": "Andrew",
                "relation_type": "mentors",
                "summary": "Invalid expiry.",
                "revealed_at_unit_order": 45,
                "valid_until_unit_order": 15,
            },
        )
        assert bad_bounds.status_code == 400

        enrich_resp = await client.post("/api/v1/titles/whiplash-2014/graph/enrich", json={})
        assert enrich_resp.status_code == 200
        assert enrich_resp.json()["status"] == "plot_unavailable"


class _SingleCallJsonLLM:
    def __init__(self, response_text: str) -> None:
        self.response_text = response_text
        self.call_count = 0
        self.last_user_prompt = ""

    async def generate_text(self, system_prompt: str, user_prompt: str) -> str:
        self.call_count += 1
        self.last_user_prompt = user_prompt
        return self.response_text

    async def stream_text(self, system_prompt: str, user_prompt: str):  # type: ignore[no-untyped-def]
        yield self.response_text


async def test_batched_timeline_extraction_uses_one_call_and_pulls_intros_back() -> None:
    batched_json = """
    {
      "slices": [
        {
          "unit_label": "00:15:00",
          "entities": [
            {
              "name": "Andrew",
              "entity_type": "character",
              "description": "Jazz drummer at Shaffer."
            },
            {
              "name": "Fletcher",
              "entity_type": "character",
              "description": "Strict band instructor."
            }
          ],
          "relations": [
            {
              "source_name": "Fletcher",
              "target_name": "Andrew",
              "relation_type": "auditions",
              "summary": "Fletcher invites Andrew to audition.",
              "valid_until_unit_order": null
            }
          ]
        },
        {
          "unit_label": "01:47:00",
          "entities": [
            {
              "name": "Andrew",
              "entity_type": "character",
              "description": "Performs final solo."
            }
          ],
          "relations": [
            {
              "source_name": "Andrew",
              "target_name": "Fletcher",
              "relation_type": "outperforms",
              "summary": "Leads the band in Caravan.",
              "valid_until_unit_order": null
            }
          ]
        }
      ]
    }
    """
    title_repo = InMemoryTitleRepo()
    title = MediaTitle(slug="whiplash-2014", name="Whiplash", media_type=MediaType.MOVIE)
    title_repo.titles_by_slug[title.slug] = title
    for minute, label in [(15, "00:15:00"), (45, "00:45:00"), (107, "01:47:00")]:
        title_repo.units_by_key[(title.id, minute)] = MediaUnit(
            title_id=title.id, unit_order=minute, label=label
        )

    fake_llm = _SingleCallJsonLLM(batched_json)
    graph_repo = LeakyFakeGraphRepo()
    graph_svc = GraphService(
        title_repo=title_repo,
        graph_repo=graph_repo,
        extractor=LLMGraphExtractor(fake_llm),
    )
    # Simulate Andrew having been shifted earlier to 00:45:00.
    await graph_svc.ingest_structured(
        "whiplash-2014",
        ProgressCursor(unit_order=45, label="00:45:00"),
        ExtractedGraphPayload(
            entities=(
                ExtractedEntity(
                    "Andrew",
                    "character",
                    "Late partial extract.",
                    image_url="https://image.tmdb.org/t/p/w185/miles.jpg",
                ),
            )
        ),
    )

    enrich_svc = PlotEnrichmentService(
        title_repo=title_repo,
        ingestion_service=IngestionService(
            title_repo=title_repo,
            chunk_repo=InMemoryChunkRepo(),
            embedder=SpyEmbedder(),
            source_adapters=default_source_adapters(),
        ),
        graph_service=graph_svc,
        plot_fetcher=StubPlotFetcher(
            "Whiplash (2014 film)",
            ["Opening at Shaffer.", "Middle conflict.", "Carnegie Hall finale."],
        ),
        llm_enabled=True,
        llm_provider_name="gemini",
    )

    res = await enrich_svc.enrich("whiplash-2014")
    assert fake_llm.call_count == 1
    assert "Andrew" in fake_llm.last_user_prompt
    assert res.status == "enriched"
    assert res.relations_upserted == 2
    assert "00:45:00" in res.message  # honestly reports skipped empty middle slice

    early = await graph_svc.get_graph("whiplash-2014", ProgressCursor(15, "00:15:00"))
    andrew = next(e for e in early.entities if e.canonical_name == "Andrew")
    assert andrew.introduced_unit_label == "00:15:00"
    assert andrew.image_url == "https://image.tmdb.org/t/p/w185/miles.jpg"
