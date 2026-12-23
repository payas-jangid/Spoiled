"""Unit tests for TMDB rich details, CatalogImportService, and POST /catalog/import."""

from typing import Any

import httpx
from httpx import ASGITransport, AsyncClient

from app.adapters.embeddings.mock import DeterministicFeatureHashEmbedder
from app.adapters.ingest.registry import default_source_adapters
from app.adapters.llm.graph_extractor import LLMGraphExtractor
from app.adapters.llm.mock import MockGroundedLLM
from app.adapters.metadata.mock import MockExternalMediaCatalog
from app.adapters.metadata.tmdb import TMDBMediaCatalogAdapter, _build_movie_checkpoints
from app.container import get_catalog_import_service
from app.domain.models import MediaType, ProgressCursor
from app.main import create_app
from app.services.catalog_import import CatalogImportService
from app.services.graph import GraphService
from app.services.ingestion import IngestionService
from tests.unit.test_graph_service import LeakyFakeGraphRepo
from tests.unit.test_ingestion_service import InMemoryChunkRepo, InMemoryTitleRepo, SpyEmbedder
from tests.unit.test_trivia_and_recommendations import (
    FailingExternalCatalog,
    InMemorySimilarityRepo,
)


def _build_import_service(
    external_catalog: Any,
) -> tuple[CatalogImportService, InMemoryTitleRepo, LeakyFakeGraphRepo]:
    title_repo = InMemoryTitleRepo()
    chunk_repo = InMemoryChunkRepo()
    graph_repo = LeakyFakeGraphRepo()
    ingestion_service = IngestionService(
        title_repo=title_repo,
        chunk_repo=chunk_repo,
        embedder=SpyEmbedder(),
        source_adapters=default_source_adapters(),
    )
    graph_service = GraphService(
        title_repo=title_repo,
        graph_repo=graph_repo,
        extractor=LLMGraphExtractor(MockGroundedLLM()),
    )
    sim_repo = InMemorySimilarityRepo(title_repo)  # type: ignore[arg-type]
    service = CatalogImportService(
        title_repo=title_repo,
        ingestion_service=ingestion_service,
        graph_service=graph_service,
        similarity_repo=sim_repo,
        embedder=DeterministicFeatureHashEmbedder(),
        external_catalog=external_catalog,
    )
    return service, title_repo, graph_repo


def test_build_movie_checkpoints_spaces_evenly_and_ends_at_runtime() -> None:
    whiplash = _build_movie_checkpoints(107, "Whiplash", "A young drummer pushes himself.")
    assert [u.unit_label for u in whiplash] == [
        "00:15:00",
        "00:30:00",
        "00:45:00",
        "01:00:00",
        "01:15:00",
        "01:30:00",
        "01:47:00",
    ]
    assert whiplash[0].unit_name == "Opening"
    assert "young drummer" in whiplash[0].raw_content
    assert whiplash[-1].unit_name == "Finale"
    assert whiplash[-1].raw_content == ""

    long_film = _build_movie_checkpoints(180, "Epic", "Three hour story.")
    assert [u.unit_label for u in long_film] == [
        "00:20:00",
        "00:40:00",
        "01:00:00",
        "01:20:00",
        "01:40:00",
        "02:00:00",
        "02:20:00",
        "02:40:00",
        "03:00:00",
    ]


async def test_catalog_import_service_imports_curated_movie_and_series_and_falls_back() -> None:
    service, title_repo, graph_repo = _build_import_service(MockExternalMediaCatalog())

    movie = await service.import_title(
        external_id="curated-coherence",
        slug="coherence-2013",
        name="Coherence",
        media_type=MediaType.MOVIE,
        description="Dinner party comet shifts.",
        genres=("Sci-Fi",),
        poster_url="/posters/coherence-2013.svg",
    )
    assert movie.units_imported == 6
    assert movie.characters_imported == 1
    assert movie.first_unit_label == "00:15:00"
    stored_movie = await title_repo.get_title_by_slug("coherence-2013")
    assert stored_movie is not None
    assert stored_movie.poster_url == "/posters/coherence-2013.svg"
    units = await title_repo.list_units(stored_movie.id)
    assert [u.label for u in units] == [
        "00:15:00",
        "00:30:00",
        "00:45:00",
        "01:00:00",
        "01:15:00",
        "01:30:00",
    ]
    entities, _ = await graph_repo.get_visible_graph(stored_movie.id, 15)
    assert len(entities) == 1

    series = await service.import_title(
        external_id="curated-dark",
        slug="dark-series",
        name="Dark",
        media_type=MediaType.TV_SHOW,
    )
    assert series.units_imported == 4
    assert series.first_unit_order == ProgressCursor.from_episode(1, 1).unit_order

    resilient, res_titles, _ = _build_import_service(FailingExternalCatalog())
    fallback = await resilient.import_title(
        external_id="tmdb-999",
        slug="fallback-film",
        name="Fallback Film",
        media_type=MediaType.MOVIE,
        description="Premise.",
    )
    assert fallback.units_imported == 4
    assert fallback.characters_imported == 0
    assert await res_titles.get_title_by_slug("fallback-film") is not None


async def test_tmdb_get_title_details_parses_movie_credits_and_tv_episodes(
    monkeypatch: Any,
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/3/movie/244786":
            return httpx.Response(
                200,
                json={
                    "id": 244786,
                    "title": "Whiplash",
                    "overview": "A promising young drummer enrolls at a cut-throat conservatory.",
                    "release_date": "2014-10-10",
                    "poster_path": "/whiplash.jpg",
                    "runtime": 107,
                    "genres": [{"name": "Drama"}, {"name": "Music"}],
                    "credits": {
                        "cast": [
                            {
                                "name": "Miles Teller",
                                "character": "Andrew Neiman (drums)",
                                "profile_path": "/miles.jpg",
                            },
                            {
                                "name": "J.K. Simmons",
                                "character": "Terence Fletcher",
                                "profile_path": "/jk.jpg",
                            },
                        ]
                    },
                },
            )
        if request.url.path == "/3/tv/70523":
            return httpx.Response(
                200,
                json={
                    "id": 70523,
                    "name": "Dark",
                    "overview": "A missing child sets four families on a frantic hunt.",
                    "first_air_date": "2017-12-01",
                    "poster_path": "/dark.jpg",
                    "genres": [{"name": "Sci-Fi"}],
                    "seasons": [{"season_number": 0}, {"season_number": 1}],
                    "aggregate_credits": {
                        "cast": [
                            {
                                "name": "Louis Hofmann",
                                "roles": [{"character": "Jonas Kahnwald"}],
                                "profile_path": "/louis.jpg",
                            }
                        ]
                    },
                },
            )
        if request.url.path == "/3/tv/70523/season/1":
            return httpx.Response(
                200,
                json={
                    "episodes": [
                        {
                            "episode_number": 1,
                            "name": "Secrets",
                            "overview": "In 2019, a local boy's disappearance stokes fear.",
                        },
                        {
                            "episode_number": 2,
                            "name": "Lies",
                            "overview": "A grim discovery prompts the police to close the caves.",
                        },
                    ]
                },
            )
        return httpx.Response(404)

    real_async_client = httpx.AsyncClient

    def mock_client(*args: Any, **kwargs: Any) -> httpx.AsyncClient:
        kwargs["transport"] = httpx.MockTransport(handler)
        return real_async_client(*args, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", mock_client)
    adapter = TMDBMediaCatalogAdapter(api_key="test-key")

    movie = await adapter.get_title_details("244786", MediaType.MOVIE)
    assert movie is not None
    assert movie.name == "Whiplash"
    assert movie.runtime_minutes == 107
    assert movie.poster_url == "https://image.tmdb.org/t/p/w342/whiplash.jpg"
    assert [u.unit_label for u in movie.units][-1] == "01:47:00"
    assert movie.cast[0].character_name == "Andrew Neiman"
    assert movie.cast[0].actor_name == "Miles Teller"
    assert movie.cast[0].image_url == "https://image.tmdb.org/t/p/w185/miles.jpg"

    tv = await adapter.get_title_details("70523", MediaType.TV_SHOW)
    assert tv is not None
    assert [u.unit_label for u in tv.units] == ["S01E01", "S01E02"]
    assert tv.units[0].unit_name == "Secrets"
    assert tv.cast[0].character_name == "Jonas Kahnwald"
    assert tv.cast[0].image_url == "https://image.tmdb.org/t/p/w185/louis.jpg"


async def test_catalog_import_http_endpoint() -> None:
    service, _, _ = _build_import_service(MockExternalMediaCatalog())
    app = create_app()
    app.dependency_overrides[get_catalog_import_service] = lambda: service

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(
            "/api/v1/catalog/import",
            json={
                "external_id": "curated-coherence",
                "slug": "coherence-2013",
                "name": "Coherence",
                "media_type": "movie",
                "description": "Eight friends at an intimate dinner party.",
                "genres": ["Sci-Fi", "Mystery"],
                "poster_url": "/posters/coherence-2013.svg",
            },
        )
    assert resp.status_code == 200
    body = resp.json()
    assert body["title_slug"] == "coherence-2013"
    assert body["units_imported"] == 6
    assert body["characters_imported"] == 1
    assert body["first_unit_label"] == "00:15:00"
    assert body["poster_url"] == "/posters/coherence-2013.svg"
