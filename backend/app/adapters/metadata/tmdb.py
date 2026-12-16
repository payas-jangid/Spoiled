"""TMDB REST API v3 adapter implementing ExternalMediaCatalogProvider."""

import re

import httpx

from app.domain.models import CatalogSearchResult, MediaType, SimilarTitleRecommendation

TMDB_BASE_URL = "https://api.themoviedb.org/3"
TMDB_POSTER_BASE = "https://image.tmdb.org/t/p/w342"


def _slugify(text: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return cleaned or "title"


class TMDBMediaCatalogAdapter:
    """Async TMDB adapter fetching real movie & TV metadata and recommendations."""

    def __init__(self, api_key: str, timeout_seconds: float = 8.0) -> None:
        self._api_key = api_key
        self._timeout = timeout_seconds

    async def search_titles(
        self,
        query: str,
        media_type: MediaType | None = None,
        limit: int = 8,
    ) -> list[CatalogSearchResult]:
        if not self._api_key or not query.strip():
            return []

        endpoint = "/search/multi"
        if media_type == MediaType.MOVIE:
            endpoint = "/search/movie"
        elif media_type in (MediaType.TV_SHOW, MediaType.ANIME):
            endpoint = "/search/tv"

        async with httpx.AsyncClient(timeout=self._timeout) as client:
            resp = await client.get(
                f"{TMDB_BASE_URL}{endpoint}",
                params={"api_key": self._api_key, "query": query.strip()},
            )
            resp.raise_for_status()
            payload = resp.json()

        results: list[CatalogSearchResult] = []
        for row in payload.get("results", []):
            raw_type = row.get("media_type") or (
                "movie" if endpoint == "/search/movie" else "tv"
            )
            if raw_type not in ("movie", "tv"):
                continue
            mapped_type = MediaType.MOVIE if raw_type == "movie" else MediaType.TV_SHOW
            title = str(row.get("title") or row.get("name") or "").strip()
            if not title:
                continue
            date_str = str(row.get("release_date") or row.get("first_air_date") or "")
            year = date_str[:4] if len(date_str) >= 4 else None
            poster_path = row.get("poster_path")
            results.append(
                CatalogSearchResult(
                    external_id=str(row["id"]),
                    slug=_slugify(f"{title}-{year}" if year else title),
                    name=title,
                    media_type=mapped_type,
                    description=str(row.get("overview") or ""),
                    release_year=year,
                    poster_url=f"{TMDB_POSTER_BASE}{poster_path}" if poster_path else None,
                    source="tmdb",
                )
            )
            if len(results) >= limit:
                break
        return results

    async def get_similar_titles(
        self,
        title_name: str,
        media_type: MediaType,
        limit: int = 6,
    ) -> list[SimilarTitleRecommendation]:
        candidates = await self.search_titles(title_name, media_type=media_type, limit=1)
        if not candidates:
            return []
        tmdb_kind = "movie" if candidates[0].media_type == MediaType.MOVIE else "tv"
        tmdb_id = candidates[0].external_id

        async with httpx.AsyncClient(timeout=self._timeout) as client:
            resp = await client.get(
                f"{TMDB_BASE_URL}/{tmdb_kind}/{tmdb_id}/recommendations",
                params={"api_key": self._api_key},
            )
            resp.raise_for_status()
            payload = resp.json()

        recs: list[SimilarTitleRecommendation] = []
        for idx, row in enumerate(payload.get("results", [])[:limit]):
            name = str(row.get("title") or row.get("name") or "").strip()
            if not name:
                continue
            poster_path = row.get("poster_path")
            vote_avg = float(row.get("vote_average") or 7.0)
            recs.append(
                SimilarTitleRecommendation(
                    slug=_slugify(name),
                    name=name,
                    media_type=MediaType.MOVIE if tmdb_kind == "movie" else MediaType.TV_SHOW,
                    description=str(row.get("overview") or ""),
                    match_reason=f"TMDB viewer overlap match ({vote_avg:.1f}/10 rating)",
                    similarity_score=max(0.55, min(0.98, 0.94 - idx * 0.04)),
                    source="tmdb",
                    in_library=False,
                    external_id=str(row.get("id") or ""),
                    poster_url=f"{TMDB_POSTER_BASE}{poster_path}" if poster_path else None,
                )
            )
        return recs
