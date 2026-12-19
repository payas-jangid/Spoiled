"""Curated offline ExternalMediaCatalogProvider for tests and zero-key runs."""

from dataclasses import dataclass

from app.domain.models import CatalogSearchResult, MediaType, SimilarTitleRecommendation


@dataclass(frozen=True)
class _CatalogEntry:
    external_id: str
    slug: str
    name: str
    media_type: MediaType
    description: str
    genres: tuple[str, ...]
    mood_tags: tuple[str, ...]
    release_year: str
    related_slugs: tuple[str, ...]


_CURATED_CATALOG: tuple[_CatalogEntry, ...] = (
    _CatalogEntry(
        external_id="curated-dark",
        slug="dark-series",
        name="Dark",
        media_type=MediaType.TV_SHOW,
        description=(
            "A vanished teenager triggers a generational puzzle connecting four "
            "families and a hidden tunnel beneath a quiet German town."
        ),
        genres=("Sci-Fi", "Mystery", "Thriller"),
        mood_tags=("time-loop", "atmospheric", "puzzle-box"),
        release_year="2017",
        related_slugs=("clockwork-paradox", "glass-observatory", "coherence-2013", "primer-2004"),
    ),
    _CatalogEntry(
        external_id="curated-coherence",
        slug="coherence-2013",
        name="Coherence",
        media_type=MediaType.MOVIE,
        description=(
            "Eight friends at an intimate dinner party experience surreal reality shifts "
            "on the night a passing comet fractures normal causality."
        ),
        genres=("Sci-Fi", "Mystery", "Psychological"),
        mood_tags=("claustrophobic", "mind-bending", "paranoia"),
        release_year="2013",
        related_slugs=("glass-observatory", "clockwork-paradox", "primer-2004", "memento-2000"),
    ),
    _CatalogEntry(
        external_id="curated-primer",
        slug="primer-2004",
        name="Primer",
        media_type=MediaType.MOVIE,
        description=(
            "Two garage engineers accidentally build a tabletop machine with unexpected "
            "temporal consequences, spiraling into mistrust and competing timelines."
        ),
        genres=("Sci-Fi", "Thriller"),
        mood_tags=("hard-sci-fi", "time-paradox", "labyrinthine"),
        release_year="2004",
        related_slugs=("clockwork-paradox", "glass-observatory", "coherence-2013", "dark-series"),
    ),
    _CatalogEntry(
        external_id="curated-knives-out",
        slug="knives-out-2019",
        name="Knives Out",
        media_type=MediaType.MOVIE,
        description=(
            "An eccentric private detective investigates the sudden death of a crime "
            "novelist inside a mansion packed with hiding-in-plain-sight motives."
        ),
        genres=("Mystery", "Crime", "Drama"),
        mood_tags=("whodunit", "deduction", "ensemble"),
        release_year="2019",
        related_slugs=("study-in-scarlet", "sherlock-bbc", "memento-2000"),
    ),
    _CatalogEntry(
        external_id="curated-sherlock",
        slug="sherlock-bbc",
        name="Sherlock",
        media_type=MediaType.TV_SHOW,
        description=(
            "An observant consulting detective and an army doctor dissect modern London "
            "crimes through rapid-fire deduction and razor-sharp chemistry."
        ),
        genres=("Crime", "Mystery", "Drama"),
        mood_tags=("deductive", "victoriana-modern", "duo"),
        release_year="2010",
        related_slugs=("study-in-scarlet", "knives-out-2019"),
    ),
    _CatalogEntry(
        external_id="curated-prestige",
        slug="the-prestige-2006",
        name="The Prestige",
        media_type=MediaType.MOVIE,
        description=(
            "Two rival Victorian stage magicians escalate from clever sabotage to extreme "
            "obsession in pursuit of creating the ultimate illusion."
        ),
        genres=("Mystery", "Drama", "Thriller"),
        mood_tags=("obsession", "unreliable-clues", "victorian"),
        release_year="2006",
        related_slugs=("study-in-scarlet", "glass-observatory", "memento-2000"),
    ),
    _CatalogEntry(
        external_id="curated-memento",
        slug="memento-2000",
        name="Memento",
        media_type=MediaType.MOVIE,
        description=(
            "A man with anterograde amnesia pieces together clues using Polaroids and "
            "tattoos in a puzzle told without spoilers from memory alone."
        ),
        genres=("Mystery", "Thriller", "Neo-Noir"),
        mood_tags=("memory-puzzle", "nonlinear", "paranoia"),
        release_year="2000",
        related_slugs=("glass-observatory", "clockwork-paradox", "the-prestige-2006"),
    ),
    _CatalogEntry(
        external_id="curated-steins-gate",
        slug="steins-gate",
        name="Steins;Gate",
        media_type=MediaType.ANIME,
        description=(
            "An eccentric Akihabara lab crew stumbles upon sending text messages back "
            "into the past, triggering unforeseen timeline ripples."
        ),
        genres=("Sci-Fi", "Thriller", "Mystery"),
        mood_tags=("time-travel", "slow-burn", "lab-mystery"),
        release_year="2011",
        related_slugs=("clockwork-paradox", "dark-series", "glass-observatory"),
    ),
)


class MockExternalMediaCatalog:
    """Offline ExternalMediaCatalogProvider returning spoiler-free recommendations."""

    async def search_titles(
        self,
        query: str,
        media_type: MediaType | None = None,
        limit: int = 8,
    ) -> list[CatalogSearchResult]:
        q = query.strip().lower()
        matches: list[CatalogSearchResult] = []
        for entry in _CURATED_CATALOG:
            if media_type is not None and entry.media_type != media_type:
                continue
            haystack = " ".join(
                [entry.name, entry.description, *entry.genres, *entry.mood_tags]
            ).lower()
            if q and q not in haystack:
                continue
            matches.append(
                CatalogSearchResult(
                    external_id=entry.external_id,
                    slug=entry.slug,
                    name=entry.name,
                    media_type=entry.media_type,
                    description=entry.description,
                    genres=entry.genres,
                    release_year=entry.release_year,
                    poster_url=f"/posters/{entry.slug}.svg",
                    source="curated",
                )
            )
            if len(matches) >= limit:
                break
        return matches

    async def get_similar_titles(
        self,
        title_name: str,
        media_type: MediaType,
        limit: int = 6,
    ) -> list[SimilarTitleRecommendation]:
        normalized = " ".join(title_name.lower().split())
        results: list[SimilarTitleRecommendation] = []
        seen: set[str] = set()

        for entry in _CURATED_CATALOG:
            if entry.name.lower() == normalized:
                continue
            name_hit = any(
                token in normalized
                for token in ("clockwork", "scarlet", "observatory", "holmes", "sherlock")
            )
            related_hit = (
                ("clockwork" in normalized and "clockwork-paradox" in entry.related_slugs)
                or ("scarlet" in normalized and "study-in-scarlet" in entry.related_slugs)
                or ("observatory" in normalized and "glass-observatory" in entry.related_slugs)
            )
            same_format = entry.media_type == media_type
            score = 0.89 if related_hit else (0.76 if same_format or name_hit else 0.62)
            if not related_hit and not name_hit and not same_format:
                continue
            if entry.slug in seen:
                continue
            seen.add(entry.slug)
            reason = (
                f"Matches {', '.join(entry.mood_tags[:2])} tone ({', '.join(entry.genres[:2])})"
            )
            results.append(
                SimilarTitleRecommendation(
                    slug=entry.slug,
                    name=entry.name,
                    media_type=entry.media_type,
                    description=entry.description,
                    genres=entry.genres,
                    mood_tags=entry.mood_tags,
                    match_reason=reason,
                    similarity_score=score,
                    source="curated",
                    in_library=False,
                    external_id=entry.external_id,
                    poster_url=f"/posters/{entry.slug}.svg",
                )
            )

        results.sort(key=lambda item: (-item.similarity_score, item.name))
        return results[:limit]
