"""TMDB REST API v3 adapter implementing ExternalMediaCatalogProvider."""

import re

import httpx

from app.domain.models import (
    CatalogCastMember,
    CatalogSearchResult,
    CatalogTitleDetails,
    CatalogUnitSpec,
    MediaType,
    ProgressCursor,
    SimilarTitleRecommendation,
)

TMDB_BASE_URL = "https://api.themoviedb.org/3"
TMDB_POSTER_BASE = "https://image.tmdb.org/t/p/w342"
TMDB_PROFILE_BASE = "https://image.tmdb.org/t/p/w185"
MAX_IMPORTED_CAST = 10
MAX_TV_SEASONS = 3
MAX_TV_EPISODES = 30


def _clean_character_name(raw_character: str, actor_name: str) -> str:
    cleaned = re.sub(r"\s*\([^)]*\)\s*", " ", raw_character or "").strip()
    cleaned = cleaned.split("/")[0].strip()
    return cleaned or actor_name.strip()


def _build_movie_checkpoints(
    runtime_minutes: int | None,
    title_name: str,
    overview: str,
) -> tuple[CatalogUnitSpec, ...]:
    total = int(runtime_minutes) if runtime_minutes and runtime_minutes >= 20 else 90
    step = 20 if total > 150 else 15
    marks: list[int] = list(range(step, total, step))
    if not marks or marks[-1] < total:
        # Avoid two checkpoints right next to each other (e.g. 105 and 107).
        if marks and total - marks[-1] <= 5:
            marks[-1] = total
        else:
            marks.append(total)

    specs: list[CatalogUnitSpec] = []
    for idx, minute in enumerate(marks):
        cursor = ProgressCursor.from_timestamp(minute)
        if idx == 0:
            name = "Opening"
            raw = f"# {title_name}\n{overview}" if overview else ""
        elif idx == len(marks) - 1:
            name = "Finale"
            raw = ""
        else:
            name = f"Checkpoint {cursor.label[:5]}"
            raw = ""
        specs.append(
            CatalogUnitSpec(
                unit_order=cursor.unit_order,
                unit_label=cursor.label,
                unit_name=name,
                raw_content=raw,
            )
        )
    return tuple(specs)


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

    async def get_title_details(
        self,
        external_id: str,
        media_type: MediaType,
    ) -> CatalogTitleDetails | None:
        if not self._api_key or not external_id.strip():
            return None

        is_movie = media_type == MediaType.MOVIE
        tmdb_kind = "movie" if is_movie else "tv"
        append_field = "credits" if is_movie else "aggregate_credits"

        async with httpx.AsyncClient(timeout=self._timeout) as client:
            resp = await client.get(
                f"{TMDB_BASE_URL}/{tmdb_kind}/{external_id.strip()}",
                params={"api_key": self._api_key, "append_to_response": append_field},
            )
            if resp.status_code == 404:
                return None
            resp.raise_for_status()
            data = resp.json()

            name = str(data.get("title") or data.get("name") or "").strip()
            if not name:
                return None

            overview = str(data.get("overview") or "").strip()
            date_str = str(data.get("release_date") or data.get("first_air_date") or "")
            year = date_str[:4] if len(date_str) >= 4 else None
            poster_path = data.get("poster_path")
            genres = tuple(
                str(g.get("name")).strip()
                for g in data.get("genres", [])
                if g.get("name")
            )

            if is_movie:
                runtime = int(data["runtime"]) if data.get("runtime") else None
                units = _build_movie_checkpoints(runtime, name, overview)
                raw_cast = (data.get("credits") or {}).get("cast") or []
            else:
                runtime = None
                units_list: list[CatalogUnitSpec] = []
                season_nums = [
                    int(s["season_number"])
                    for s in data.get("seasons", [])
                    if isinstance(s.get("season_number"), int) and s["season_number"] >= 1
                ]
                for season_num in sorted(season_nums)[:MAX_TV_SEASONS]:
                    if len(units_list) >= MAX_TV_EPISODES:
                        break
                    s_resp = await client.get(
                        f"{TMDB_BASE_URL}/tv/{external_id.strip()}/season/{season_num}",
                        params={"api_key": self._api_key},
                    )
                    if s_resp.status_code != 200:
                        continue
                    s_data = s_resp.json()
                    for ep in s_data.get("episodes", []):
                        ep_num = ep.get("episode_number")
                        if not isinstance(ep_num, int) or ep_num < 1:
                            continue
                        cursor = ProgressCursor.from_episode(season_num, ep_num)
                        ep_name = str(ep.get("name") or "").strip()
                        ep_overview = str(ep.get("overview") or "").strip()
                        if not ep_overview and len(units_list) == 0:
                            ep_overview = overview
                        raw = f"# {cursor.label}: {ep_name}\n{ep_overview}" if ep_overview else ""
                        units_list.append(
                            CatalogUnitSpec(
                                unit_order=cursor.unit_order,
                                unit_label=cursor.label,
                                unit_name=ep_name,
                                season_number=season_num,
                                episode_number=ep_num,
                                raw_content=raw,
                            )
                        )
                        if len(units_list) >= MAX_TV_EPISODES:
                            break
                if not units_list:
                    cursor = ProgressCursor.from_episode(1, 1)
                    units_list.append(
                        CatalogUnitSpec(
                            unit_order=cursor.unit_order,
                            unit_label=cursor.label,
                            unit_name="Premiere",
                            season_number=1,
                            episode_number=1,
                            raw_content=f"# {name}\n{overview}" if overview else "",
                        )
                    )
                units = tuple(units_list)
                raw_cast = (data.get("aggregate_credits") or {}).get("cast") or []

        cast_members: list[CatalogCastMember] = []
        seen_names: set[str] = set()
        for idx, member in enumerate(raw_cast):
            actor_name = str(member.get("name") or "").strip()
            if is_movie:
                raw_role = str(member.get("character") or "")
            else:
                roles = member.get("roles") or []
                raw_role = str(roles[0].get("character") or "") if roles else ""
            char_name = _clean_character_name(raw_role, actor_name)
            if not char_name:
                continue
            key = " ".join(char_name.lower().split())
            if key in seen_names:
                continue
            seen_names.add(key)
            profile_path = member.get("profile_path")
            cast_members.append(
                CatalogCastMember(
                    character_name=char_name,
                    actor_name=actor_name,
                    image_url=f"{TMDB_PROFILE_BASE}{profile_path}" if profile_path else None,
                    order=idx,
                )
            )
            if len(cast_members) >= MAX_IMPORTED_CAST:
                break

        return CatalogTitleDetails(
            external_id=str(data.get("id") or external_id),
            slug=_slugify(f"{name}-{year}" if year else name),
            name=name,
            media_type=media_type,
            description=overview,
            genres=genres,
            release_year=year,
            poster_url=f"{TMDB_POSTER_BASE}{poster_path}" if poster_path else None,
            runtime_minutes=runtime,
            units=units,
            cast=tuple(cast_members),
            source="tmdb",
        )
