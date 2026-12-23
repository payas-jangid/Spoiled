"""Unit and API route tests for TriviaService and RecommendationService."""

import math
from uuid import UUID

import pytest
from httpx import ASGITransport, AsyncClient

from app.adapters.embeddings.mock import DeterministicFeatureHashEmbedder
from app.adapters.metadata.mock import MockExternalMediaCatalog
from app.container import (
    get_recommendation_service,
    get_title_repository,
    get_trivia_service,
)
from app.domain.models import (
    CatalogSearchResult,
    MediaTitle,
    MediaType,
    MediaUnit,
    ProgressCursor,
    SimilarTitleRecommendation,
    StoryTrivia,
    TitleThemeProfile,
    TriviaCategory,
)
from app.main import create_app
from app.services.recommendations import RecommendationService
from app.services.trivia import TriviaService


class InMemoryTitleRepo:
    def __init__(self, titles: list[MediaTitle] | None = None) -> None:
        self._titles = {t.slug: t for t in (titles or [])}
        self._units: dict[UUID, list[MediaUnit]] = {}

    async def upsert_title(self, title: MediaTitle) -> MediaTitle:
        self._titles[title.slug] = title
        return title

    async def get_title_by_id(self, title_id: UUID) -> MediaTitle | None:
        return next((t for t in self._titles.values() if t.id == title_id), None)

    async def get_title_by_slug(self, slug: str) -> MediaTitle | None:
        return self._titles.get(slug)

    async def list_titles(self) -> list[MediaTitle]:
        return list(self._titles.values())

    async def upsert_unit(self, unit: MediaUnit) -> MediaUnit:
        self._units.setdefault(unit.title_id, []).append(unit)
        return unit

    async def list_units(self, title_id: UUID) -> list[MediaUnit]:
        return sorted(self._units.get(title_id, []), key=lambda u: u.unit_order)


class InMemoryTriviaRepo:
    def __init__(self) -> None:
        self.items: list[StoryTrivia] = []

    async def upsert_trivia(self, trivia: StoryTrivia) -> StoryTrivia:
        self.items.append(trivia)
        return trivia

    async def list_visible_trivia(self, title_id: UUID, max_unit_order: int) -> list[StoryTrivia]:
        return [
            item
            for item in self.items
            if item.title_id == title_id and item.revealed_at_unit_order <= max_unit_order
        ]

    async def count_locked_trivia(self, title_id: UUID, max_unit_order: int) -> int:
        return sum(
            1
            for item in self.items
            if item.title_id == title_id and item.revealed_at_unit_order > max_unit_order
        )


class InMemorySimilarityRepo:
    def __init__(self, title_repo: InMemoryTitleRepo) -> None:
        self._title_repo = title_repo
        self._profiles: dict[UUID, TitleThemeProfile] = {}

    async def upsert_theme_profile(self, profile: TitleThemeProfile) -> TitleThemeProfile:
        self._profiles[profile.title_id] = profile
        return profile

    async def get_theme_profile(self, title_id: UUID) -> TitleThemeProfile | None:
        return self._profiles.get(title_id)

    async def find_similar_titles(
        self, title_id: UUID, limit: int = 6
    ) -> list[tuple[MediaTitle, TitleThemeProfile, float]]:
        target = self._profiles.get(title_id)
        if target is None or target.theme_embedding is None:
            return []

        results: list[tuple[MediaTitle, TitleThemeProfile, float]] = []
        for title in await self._title_repo.list_titles():
            if title.id == title_id:
                continue
            prof = self._profiles.get(title.id)
            if prof is None or prof.theme_embedding is None:
                continue
            dot = sum(
                a * b
                for a, b in zip(target.theme_embedding, prof.theme_embedding, strict=True)
            )
            results.append((title, prof, max(0.0, min(1.0, dot if not math.isnan(dot) else 0.0))))
        results.sort(key=lambda pair: -pair[2])
        return results[:limit]


class FailingExternalCatalog:
    async def search_titles(
        self, query: str, media_type: MediaType | None = None, limit: int = 8
    ) -> list[CatalogSearchResult]:
        return []

    async def get_similar_titles(
        self, title_name: str, media_type: MediaType, limit: int = 6
    ) -> list[SimilarTitleRecommendation]:
        raise RuntimeError("TMDB offline")

    async def get_title_details(
        self, external_id: str, media_type: MediaType
    ) -> None:
        raise RuntimeError("TMDB offline")


@pytest.fixture
def demo_titles() -> list[MediaTitle]:
    return [
        MediaTitle(
            slug="glass-observatory",
            name="The Glass Observatory",
            media_type=MediaType.MOVIE,
            description="Snowbound Alpine sci-fi thriller with acoustic echoes.",
        ),
        MediaTitle(
            slug="clockwork-paradox",
            name="The Clockwork Paradox",
            media_type=MediaType.TV_SHOW,
            description="Coastal sci-fi mystery about frozen clocks and archives.",
        ),
    ]


async def test_trivia_service_hides_future_trivia_and_reports_locked_count(
    demo_titles: list[MediaTitle],
) -> None:
    title_repo = InMemoryTitleRepo(demo_titles)
    trivia_repo = InMemoryTriviaRepo()
    service = TriviaService(title_repo=title_repo, trivia_repo=trivia_repo)

    await service.add_trivia(
        "glass-observatory",
        ProgressCursor.from_timestamp(15),
        TriviaCategory.PRODUCTION,
        "Dome chime effect",
        "Bowed frozen ladder with a cello bow.",
        scene_ref="00:15:00",
    )
    await service.add_trivia(
        "glass-observatory",
        ProgressCursor.from_timestamp(78),
        TriviaCategory.QUIZ,
        "Secret whistleblower reveal",
        "Marcus leaked the 1998 prism records.",
        scene_ref="01:18:00",
    )

    early = await service.list_trivia("glass-observatory", ProgressCursor.from_timestamp(15))
    assert len(early.items) == 1
    assert early.items[0].prompt == "Dome chime effect"
    assert early.locked_count == 1

    full = await service.list_trivia("glass-observatory", ProgressCursor.from_timestamp(78))
    assert len(full.items) == 2
    assert full.locked_count == 0


async def test_recommendation_service_combines_pgvector_and_external_gracefully(
    demo_titles: list[MediaTitle],
) -> None:
    title_repo = InMemoryTitleRepo(demo_titles)
    sim_repo = InMemorySimilarityRepo(title_repo)
    service = RecommendationService(
        title_repo=title_repo,
        similarity_repo=sim_repo,
        embedder=DeterministicFeatureHashEmbedder(),
        external_catalog=MockExternalMediaCatalog(),
    )

    recs = await service.get_similar_titles("glass-observatory", limit=5)
    assert any(r.slug == "clockwork-paradox" and r.in_library for r in recs)
    assert any(not r.in_library and r.source == "curated" for r in recs)

    resilient = RecommendationService(
        title_repo=title_repo,
        similarity_repo=sim_repo,
        embedder=DeterministicFeatureHashEmbedder(),
        external_catalog=FailingExternalCatalog(),
    )
    fallback = await resilient.get_similar_titles("glass-observatory", limit=4)
    assert len(fallback) == 1
    assert fallback[0].slug == "clockwork-paradox"


async def test_trivia_and_recommendation_http_endpoints(demo_titles: list[MediaTitle]) -> None:
    title_repo = InMemoryTitleRepo(demo_titles)
    trivia_repo = InMemoryTriviaRepo()
    sim_repo = InMemorySimilarityRepo(title_repo)
    trivia_svc = TriviaService(title_repo=title_repo, trivia_repo=trivia_repo)
    rec_svc = RecommendationService(
        title_repo=title_repo,
        similarity_repo=sim_repo,
        embedder=DeterministicFeatureHashEmbedder(),
        external_catalog=MockExternalMediaCatalog(),
    )

    app = create_app()
    app.dependency_overrides[get_title_repository] = lambda: title_repo
    app.dependency_overrides[get_trivia_service] = lambda: trivia_svc
    app.dependency_overrides[get_recommendation_service] = lambda: rec_svc

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        post_resp = await client.post(
            "/api/v1/titles/glass-observatory/trivia",
            json={
                "category": "easter_egg",
                "prompt": "Wrong-wrist watch clue",
                "fact": "Signed the manifest hastily left-handed.",
                "revealed_at_unit_order": 42,
                "revealed_unit_label": "00:42:00",
                "author": "Payas",
            },
        )
        assert post_resp.status_code == 201

        early_resp = await client.get("/api/v1/titles/glass-observatory/trivia?unit_order=15")
        assert early_resp.status_code == 200
        assert early_resp.json()["items"] == []
        assert early_resp.json()["locked_count"] == 1

        late_resp = await client.get("/api/v1/titles/glass-observatory/trivia?unit_order=42")
        assert late_resp.status_code == 200
        assert len(late_resp.json()["items"]) == 1
        assert late_resp.json()["locked_count"] == 0

        sim_resp = await client.get("/api/v1/titles/glass-observatory/similar?limit=4")
        assert sim_resp.status_code == 200
        recs = sim_resp.json()["recommendations"]
        assert len(recs) >= 2
        assert any(r["source"] == "curated" and r["poster_url"] for r in recs)

        discover_resp = await client.get("/api/v1/catalog/discover?q=coherence&media_type=movie")
        assert discover_resp.status_code == 200
        assert discover_resp.json()[0]["name"] == "Coherence"
        assert discover_resp.json()[0]["poster_url"] == "/posters/coherence-2013.svg"
