"""Application service for spoiler-free similar title recommendations and catalog discovery."""

import logging
from collections.abc import Sequence

from app.domain.errors import NotFoundError
from app.domain.models import (
    CatalogSearchResult,
    MediaTitle,
    MediaType,
    SimilarTitleRecommendation,
    TitleThemeProfile,
)
from app.domain.ports import (
    EmbeddingProvider,
    ExternalMediaCatalogProvider,
    TitleRepository,
    TitleSimilarityRepository,
)

logger = logging.getLogger(__name__)


def _normalize_title_key(name: str) -> str:
    return " ".join(name.lower().split())


def _build_theme_text(
    title: MediaTitle,
    genres: Sequence[str],
    mood_tags: Sequence[str],
    pitch: str,
) -> str:
    parts = [
        title.name,
        title.media_type.replace("_", " "),
        pitch or title.description,
    ]
    if genres:
        parts.append("Genres: " + ", ".join(genres))
    if mood_tags:
        parts.append("Moods: " + ", ".join(mood_tags))
    return ". ".join(p for p in parts if p)


class RecommendationService:
    """Combines pgvector theme matching and external catalog recommendations without spoilers."""

    def __init__(
        self,
        title_repo: TitleRepository,
        similarity_repo: TitleSimilarityRepository,
        embedder: EmbeddingProvider,
        external_catalog: ExternalMediaCatalogProvider,
    ) -> None:
        self._title_repo = title_repo
        self._similarity_repo = similarity_repo
        self._embedder = embedder
        self._external_catalog = external_catalog

    async def upsert_theme_profile(
        self,
        title: MediaTitle,
        genres: Sequence[str] = (),
        mood_tags: Sequence[str] = (),
        spoiler_free_pitch: str = "",
    ) -> TitleThemeProfile:
        """Compute spoiler-free theme embedding and persist TitleThemeProfile."""
        theme_text = _build_theme_text(title, genres, mood_tags, spoiler_free_pitch)
        vectors = await self._embedder.embed_texts([theme_text])
        embedding = tuple(vectors[0]) if vectors else None
        profile = TitleThemeProfile(
            title_id=title.id,
            genres=tuple(genres),
            mood_tags=tuple(mood_tags),
            spoiler_free_pitch=spoiler_free_pitch or title.description,
            theme_embedding=embedding,
        )
        return await self._similarity_repo.upsert_theme_profile(profile)

    async def _ensure_library_profiles(self) -> None:
        titles = await self._title_repo.list_titles()
        for entry in titles:
            existing = await self._similarity_repo.get_theme_profile(entry.id)
            if existing is None or existing.theme_embedding is None:
                await self.upsert_theme_profile(entry, spoiler_free_pitch=entry.description)

    async def get_similar_titles(
        self,
        title_slug: str,
        limit: int = 6,
    ) -> list[SimilarTitleRecommendation]:
        """Return combined pgvector library matches and external recommendations."""
        title = await self._title_repo.get_title_by_slug(title_slug)
        if title is None:
            raise NotFoundError(f"Title '{title_slug}' not found")

        await self._ensure_library_profiles()
        target_profile = await self._similarity_repo.get_theme_profile(title.id)
        target_genres = set(target_profile.genres) if target_profile else set()

        local_matches = await self._similarity_repo.find_similar_titles(title.id, limit=limit)
        local_recs: list[SimilarTitleRecommendation] = []
        external_recs: list[SimilarTitleRecommendation] = []
        seen_names: set[str] = {_normalize_title_key(title.name)}

        for peer_title, peer_profile, score in local_matches:
            key = _normalize_title_key(peer_title.name)
            if key in seen_names:
                continue
            seen_names.add(key)

            shared_genres = sorted(target_genres & set(peer_profile.genres))
            if shared_genres:
                reason = f"Shares {', '.join(shared_genres[:2])} themes (pgvector library match)"
            elif peer_profile.mood_tags:
                reason = (
                    f"Similar {', '.join(peer_profile.mood_tags[:2])} atmosphere (pgvector match)"
                )
            else:
                reason = "Similar spoiler-free tone in your Spoiled library"

            local_recs.append(
                SimilarTitleRecommendation(
                    slug=peer_title.slug,
                    name=peer_title.name,
                    media_type=peer_title.media_type,
                    description=peer_profile.spoiler_free_pitch or peer_title.description,
                    genres=peer_profile.genres,
                    mood_tags=peer_profile.mood_tags,
                    match_reason=reason,
                    similarity_score=round(min(0.98, max(0.50, 0.50 + score * 0.48)), 4),
                    source="local_pgvector",
                    in_library=True,
                    poster_url=peer_title.poster_url,
                )
            )

        try:
            external = await self._external_catalog.get_similar_titles(
                title.name,
                title.media_type,
                limit=limit,
            )
            for rec in external:
                key = _normalize_title_key(rec.name)
                if key in seen_names:
                    continue
                seen_names.add(key)
                external_recs.append(rec)
        except Exception as exc:  # noqa: BLE001
            logger.warning("External similar-title lookup failed for %s: %s", title.slug, exc)

        local_recs.sort(key=lambda item: (-item.similarity_score, item.name))
        external_recs.sort(key=lambda item: (-item.similarity_score, item.name))
        # Ensure already-indexed library matches always surface cleanly alongside external picks.
        reserved_local = min(2, len(local_recs), limit)
        merged = local_recs[:reserved_local] + external_recs
        if len(merged) < limit:
            merged.extend(local_recs[reserved_local:])
        return merged[:limit]

    async def discover_catalog(
        self,
        query: str,
        media_type: MediaType | None = None,
        limit: int = 8,
    ) -> list[CatalogSearchResult]:
        """Search external or curated catalog for movies/shows to import."""
        return await self._external_catalog.search_titles(
            query=query,
            media_type=media_type,
            limit=limit,
        )
