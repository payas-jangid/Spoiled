"""Application service enriching a title's timeline and graph from plot paragraphs."""

import logging
import re
from collections.abc import Sequence
from dataclasses import dataclass

from app.domain.errors import ExternalDependencyError, NotFoundError
from app.domain.models import (
    IngestionJob,
    MediaUnit,
    ProgressCursor,
)
from app.domain.ports import TitleRepository
from app.services.graph import GraphService
from app.services.ingestion import IngestionService

logger = logging.getLogger(__name__)

_YEAR_SLUG_RE = re.compile(r"-((?:19|20)\d{2})$")


@dataclass(frozen=True, slots=True)
class PlotEnrichResult:
    """Summary returned after indexing ordered plot text and optional LLM extraction."""

    status: str
    title_slug: str
    source_title: str | None
    units_indexed: int
    entities_upserted: int
    relations_upserted: int
    llm_enabled: bool
    message: str


def distribute_paragraphs_across_units(
    paragraphs: Sequence[str],
    units: Sequence[MediaUnit],
) -> list[tuple[MediaUnit, str]]:
    """Map ordered chronological paragraphs proportionally onto ordered MediaUnits."""
    clean_paras = [p.strip() for p in paragraphs if p.strip()]
    if not clean_paras or not units:
        return []

    n_units = len(units)
    n_paras = len(clean_paras)
    if n_paras <= n_units:
        # Spread paragraphs evenly across the timeline from opening to finale.
        assignments: dict[int, list[str]] = {}
        for idx, para in enumerate(clean_paras):
            unit_idx = 0 if n_paras == 1 else round(idx * (n_units - 1) / (n_paras - 1))
            assignments.setdefault(unit_idx, []).append(para)
        return [
            (units[unit_idx], "\n\n".join(texts))
            for unit_idx, texts in sorted(assignments.items())
        ]

    # More paragraphs than units: bucket chronologically with zero reordering.
    buckets: list[list[str]] = [[] for _ in range(n_units)]
    for idx, para in enumerate(clean_paras):
        unit_idx = min(n_units - 1, (idx * n_units) // n_paras)
        buckets[unit_idx].append(para)
    return [
        (units[unit_idx], "\n\n".join(texts))
        for unit_idx, texts in enumerate(buckets)
        if texts
    ]


class PlotEnrichmentService:
    """Indexes ordered plot paragraphs per checkpoint and extracts spoiler-gated graph links."""

    def __init__(
        self,
        title_repo: TitleRepository,
        ingestion_service: IngestionService,
        graph_service: GraphService,
        *,
        plot_fetcher: object | None = None,
        llm_enabled: bool = False,
        llm_provider_name: str = "mock",
    ) -> None:
        self._title_repo = title_repo
        self._ingestion_service = ingestion_service
        self._graph_service = graph_service
        self._plot_fetcher = plot_fetcher
        self._llm_enabled = llm_enabled
        self._llm_provider_name = llm_provider_name

    async def enrich(
        self,
        slug: str,
        *,
        raw_text: str | None = None,
    ) -> PlotEnrichResult:
        """Index ordered plot text onto checkpoints and optionally run LLM graph extraction."""
        title = await self._title_repo.get_title_by_slug(slug)
        if title is None:
            raise NotFoundError(f"Title '{slug}' not found")

        units = await self._title_repo.list_units(title.id)
        if not units:
            raise NotFoundError(f"No checkpoints/episodes found for '{slug}'")

        source_title: str | None = None
        if raw_text and raw_text.strip():
            paragraphs = [
                block.strip()
                for block in re.split(r"\n\s*\n+", raw_text.strip())
                if block.strip()
            ]
            source_title = "Pasted Plot Notes"
        elif self._plot_fetcher is not None:
            year_match = _YEAR_SLUG_RE.search(title.slug)
            year_hint = year_match.group(1) if year_match else None
            try:
                source_title, paragraphs = await self._plot_fetcher.fetch_plot_paragraphs(  # type: ignore[attr-defined]
                    title.name,
                    title.media_type,
                    year_hint=year_hint,
                )
            except Exception as exc:  # noqa: BLE001
                logger.warning("Plot fetch failed for %s: %s", slug, exc)
                return PlotEnrichResult(
                    status="plot_unavailable",
                    title_slug=slug,
                    source_title=None,
                    units_indexed=0,
                    entities_upserted=0,
                    relations_upserted=0,
                    llm_enabled=self._llm_enabled,
                    message=(
                        "Could not fetch a plot summary automatically. "
                        "Paste notes below or add links manually."
                    ),
                )
        else:
            paragraphs = []

        if not paragraphs:
            return PlotEnrichResult(
                status="plot_unavailable",
                title_slug=slug,
                source_title=None,
                units_indexed=0,
                entities_upserted=0,
                relations_upserted=0,
                llm_enabled=self._llm_enabled,
                message=(
                    "No Wikipedia plot section found for this title yet. "
                    "Paste scene notes or add links manually below."
                ),
            )

        slices = distribute_paragraphs_across_units(paragraphs, units)
        for unit, text in slices:
            await self._ingestion_service.ingest(
                IngestionJob(
                    title_slug=title.slug,
                    title_name=title.name,
                    media_type=title.media_type,
                    unit_order=unit.unit_order,
                    unit_label=unit.label,
                    unit_name=unit.name,
                    title_description=title.description,
                    source_type="markdown",
                    raw_content=f"# {unit.label} · {unit.name or title.name}\n{text}",
                    season_number=unit.season_number,
                    episode_number=unit.episode_number,
                    chapter_number=unit.chapter_number,
                    poster_url=title.poster_url,
                )
            )

        if not self._llm_enabled:
            return PlotEnrichResult(
                status="plot_indexed_needs_llm",
                title_slug=slug,
                source_title=source_title,
                units_indexed=len(slices),
                entities_upserted=0,
                relations_upserted=0,
                llm_enabled=False,
                message=(
                    f"Indexed {len(slices)} checkpoints from {source_title or 'plot notes'} "
                    "for spoiler-safe Q&A. Set LLM_PROVIDER=gemini + LLM_API_KEY on Render "
                    "to auto-extract character relationships & intro timestamps, or add links "
                    "manually below."
                ),
            )

        # Gather existing cast names so the LLM matches TMDB character names & portraits.
        latest_unit = units[-1]
        existing_graph = await self._graph_service.get_graph(
            slug,
            ProgressCursor(unit_order=latest_unit.unit_order, label=latest_unit.label),
            resolved_title=title,
        )
        known_cast = [
            e.canonical_name for e in existing_graph.entities if e.entity_type == "character"
        ]
        ordered_cursor_slices = [
            (ProgressCursor(unit_order=unit.unit_order, label=unit.label), text)
            for unit, text in slices
        ]

        try:
            (
                total_entities,
                total_relations,
                skipped_labels,
            ) = await self._graph_service.extract_timeline_and_store(
                slug=slug,
                slices=ordered_cursor_slices,
                known_cast=known_cast,
            )
        except ExternalDependencyError as exc:
            logger.warning("Batched LLM timeline extraction failed for %s: %s", slug, exc)
            return PlotEnrichResult(
                status="extraction_failed",
                title_slug=slug,
                source_title=source_title,
                units_indexed=len(slices),
                entities_upserted=0,
                relations_upserted=0,
                llm_enabled=True,
                message=(
                    f"Indexed {len(slices)} checkpoints for Q&A, but LLM graph extraction "
                    "failed. Check LLM_API_KEY / LLM_MODEL or try again in a moment."
                ),
            )

        if total_relations == 0 and total_entities == 0:
            return PlotEnrichResult(
                status="extraction_failed",
                title_slug=slug,
                source_title=source_title,
                units_indexed=len(slices),
                entities_upserted=0,
                relations_upserted=0,
                llm_enabled=True,
                message=(
                    f"Indexed {len(slices)} checkpoints for Q&A, but no relationships were "
                    "extracted. Check LLM_API_KEY / LLM_MODEL or add links manually."
                ),
            )

        skipped_note = (
            f" (skipped empty slices: {', '.join(skipped_labels)})"
            if skipped_labels
            else ""
        )
        return PlotEnrichResult(
            status="enriched",
            title_slug=slug,
            source_title=source_title,
            units_indexed=len(slices),
            entities_upserted=total_entities,
            relations_upserted=total_relations,
            llm_enabled=True,
            message=(
                f"Built {total_relations} relationship links across "
                f"{len(slices) - len(skipped_labels)}/{len(slices)} checkpoints "
                f"from {source_title or 'plot notes'} ({self._llm_provider_name}){skipped_note}."
            ),
        )
