"""Application service importing full timeline checkpoints and cast portraits."""

import logging

from app.domain.models import (
    CatalogImportResult,
    CatalogUnitSpec,
    ExtractedEntity,
    ExtractedGraphPayload,
    IngestionJob,
    MediaTitle,
    MediaType,
    MediaUnit,
    ProgressCursor,
    TitleThemeProfile,
)
from app.domain.ports import (
    EmbeddingProvider,
    ExternalMediaCatalogProvider,
    TitleRepository,
    TitleSimilarityRepository,
)
from app.services.graph import GraphService
from app.services.ingestion import IngestionService

logger = logging.getLogger(__name__)


def _fallback_units(
    name: str,
    media_type: MediaType,
    description: str,
) -> tuple[CatalogUnitSpec, ...]:
    if media_type == MediaType.MOVIE:
        marks = [(15, "Opening"), (30, "Checkpoint 00:30"), (60, "Midpoint"), (90, "Finale")]
        return tuple(
            CatalogUnitSpec(
                unit_order=ProgressCursor.from_timestamp(minute).unit_order,
                unit_label=ProgressCursor.from_timestamp(minute).label,
                unit_name=label,
                raw_content=f"# {name}\n{description}" if idx == 0 and description else "",
            )
            for idx, (minute, label) in enumerate(marks)
        )
    if media_type in (MediaType.TV_SHOW, MediaType.ANIME):
        cursor = ProgressCursor.from_episode(1, 1)
        return (
            CatalogUnitSpec(
                unit_order=cursor.unit_order,
                unit_label=cursor.label,
                unit_name="Premiere",
                season_number=1,
                episode_number=1,
                raw_content=f"# {name}\n{description}" if description else "",
            ),
        )
    cursor = ProgressCursor.from_chapter(1)
    return (
        CatalogUnitSpec(
            unit_order=cursor.unit_order,
            unit_label=cursor.label,
            unit_name="Chapter 1",
            raw_content=f"# {name}\n{description}" if description else "",
        ),
    )


class CatalogImportService:
    """Imports a movie/series with runtime checkpoints or episodes and billed cast."""

    def __init__(
        self,
        title_repo: TitleRepository,
        ingestion_service: IngestionService,
        graph_service: GraphService,
        similarity_repo: TitleSimilarityRepository,
        embedder: EmbeddingProvider,
        external_catalog: ExternalMediaCatalogProvider,
    ) -> None:
        self._title_repo = title_repo
        self._ingestion_service = ingestion_service
        self._graph_service = graph_service
        self._similarity_repo = similarity_repo
        self._embedder = embedder
        self._external_catalog = external_catalog

    async def import_title(
        self,
        *,
        external_id: str,
        slug: str,
        name: str,
        media_type: MediaType,
        description: str = "",
        genres: tuple[str, ...] = (),
        poster_url: str | None = None,
    ) -> CatalogImportResult:
        """Fetch full catalog details and idempotently persist title, units, and cast."""
        details = None
        if external_id.strip():
            try:
                details = await self._external_catalog.get_title_details(external_id, media_type)
            except Exception as exc:  # noqa: BLE001
                logger.warning("Failed fetching catalog details for %s: %s", external_id, exc)

        resolved_slug = (slug or (details.slug if details else "")).strip() or "title"
        resolved_name = (details.name if details and details.name else name).strip()
        resolved_desc = (details.description if details and details.description else description)
        resolved_poster = poster_url or (details.poster_url if details else None)
        resolved_genres = details.genres if details and details.genres else genres
        resolved_source = details.source if details else "manual"
        units = (
            details.units
            if details and details.units
            else _fallback_units(resolved_name, media_type, resolved_desc)
        )

        title = await self._title_repo.upsert_title(
            MediaTitle(
                slug=resolved_slug,
                name=resolved_name,
                media_type=media_type,
                description=resolved_desc,
                poster_url=resolved_poster,
            )
        )

        profile_text = " ".join(
            [
                f"Title: {title.name}",
                f"Format: {title.media_type}",
                f"Genres: {', '.join(resolved_genres)}" if resolved_genres else "",
                resolved_desc,
            ]
        ).strip()
        embeddings = await self._embedder.embed_texts([profile_text])
        await self._similarity_repo.upsert_theme_profile(
            TitleThemeProfile(
                title_id=title.id,
                genres=tuple(resolved_genres),
                spoiler_free_pitch=resolved_desc,
                theme_embedding=embeddings[0] if embeddings else None,
            )
        )

        for unit_spec in units:
            if unit_spec.raw_content.strip():
                await self._ingestion_service.ingest(
                    IngestionJob(
                        title_slug=resolved_slug,
                        title_name=resolved_name,
                        media_type=media_type,
                        unit_order=unit_spec.unit_order,
                        unit_label=unit_spec.unit_label,
                        unit_name=unit_spec.unit_name,
                        title_description=resolved_desc,
                        source_type="markdown",
                        raw_content=unit_spec.raw_content,
                        season_number=unit_spec.season_number,
                        episode_number=unit_spec.episode_number,
                        poster_url=resolved_poster,
                    )
                )
            else:
                await self._title_repo.upsert_unit(
                    MediaUnit(
                        title_id=title.id,
                        unit_order=unit_spec.unit_order,
                        label=unit_spec.unit_label,
                        name=unit_spec.unit_name,
                        season_number=unit_spec.season_number,
                        episode_number=unit_spec.episode_number,
                    )
                )

        first_unit = units[0]
        characters_imported = 0
        if details and details.cast:
            # Pin imported cast at first_unit order so they show immediately,
            # labeled "Cast" until real intro timestamps come from plot extraction.
            first_cursor = ProgressCursor(
                unit_order=first_unit.unit_order,
                label="Cast",
            )
            payload = ExtractedGraphPayload(
                entities=tuple(
                    ExtractedEntity(
                        name=member.character_name,
                        entity_type="character",
                        description=(
                            f"Portrayed by {member.actor_name}."
                            if member.actor_name
                            else "Featured cast member."
                        ),
                        image_url=member.image_url,
                    )
                    for member in details.cast
                ),
            )
            graph_res = await self._graph_service.ingest_structured(
                slug=resolved_slug,
                cursor=first_cursor,
                payload=payload,
            )
            characters_imported = graph_res.entities_upserted

        return CatalogImportResult(
            title_slug=resolved_slug,
            title_name=resolved_name,
            media_type=media_type,
            poster_url=resolved_poster,
            units_imported=len(units),
            characters_imported=characters_imported,
            first_unit_order=first_unit.unit_order,
            first_unit_label=first_unit.unit_label,
            source=resolved_source,
        )
