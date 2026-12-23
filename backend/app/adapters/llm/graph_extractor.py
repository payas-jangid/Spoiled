"""Pydantic-validated LLM entity and relationship extractor."""

import re
from collections.abc import Sequence
from typing import Literal

from pydantic import BaseModel, Field, ValidationError

from app.domain.errors import ExternalDependencyError
from app.domain.models import ExtractedEntity, ExtractedGraphPayload, ExtractedRelation
from app.domain.ports import LLMProvider

GRAPH_EXTRACTION_MARKER = "EXTRACTED_GRAPH_JSON"

GRAPH_SYSTEM_PROMPT = (
    f"[{GRAPH_EXTRACTION_MARKER}] You extract structured story entities and directed "
    "relationships strictly from the provided episode or chapter text. "
    "Return ONLY valid JSON matching: "
    '{"entities":[{"name":"...","entity_type":"character|faction|location|artifact",'
    '"description":"..."}],"relations":[{"source_name":"...","target_name":"...",'
    '"relation_type":"snake_case_verb","summary":"...","valid_until_unit_order":null}]}. '
    "Do not include markdown or facts from outside the provided unit."
)

_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE)


class ExtractedEntitySchema(BaseModel):
    """Pydantic schema validating an extracted story entity."""

    name: str = Field(min_length=1, max_length=120)
    entity_type: Literal["character", "faction", "location", "artifact"] = "character"
    description: str = Field(default="", max_length=500)


class ExtractedRelationSchema(BaseModel):
    """Pydantic schema validating an extracted directed relationship."""

    source_name: str = Field(min_length=1, max_length=120)
    target_name: str = Field(min_length=1, max_length=120)
    relation_type: str = Field(min_length=1, max_length=60)
    summary: str = Field(min_length=1, max_length=500)
    valid_until_unit_order: int | None = Field(default=None, ge=1)


class ExtractedGraphSchema(BaseModel):
    """Root Pydantic schema validating structured graph JSON from an LLM."""

    entities: list[ExtractedEntitySchema] = Field(default_factory=list)
    relations: list[ExtractedRelationSchema] = Field(default_factory=list)


class TimelineExtractionSliceSchema(BaseModel):
    """Per-checkpoint slice returned inside a batched timeline extraction."""

    unit_label: str = Field(min_length=1, max_length=32)
    entities: list[ExtractedEntitySchema] = Field(default_factory=list)
    relations: list[ExtractedRelationSchema] = Field(default_factory=list)


class BatchedTimelineGraphSchema(BaseModel):
    """Root Pydantic schema for single-call multi-checkpoint graph extraction."""

    slices: list[TimelineExtractionSliceSchema] = Field(default_factory=list)


TIMELINE_GRAPH_SYSTEM_PROMPT = (
    f"[{GRAPH_EXTRACTION_MARKER}] You extract a chronological, spoiler-safe story graph "
    "across numbered checkpoint slices. "
    "Return ONLY valid JSON matching: "
    '{"slices":[{"unit_label":"...","entities":[{"name":"...",'
    '"entity_type":"character|faction|location|artifact","description":"..."}],'
    '"relations":[{"source_name":"...","target_name":"...",'
    '"relation_type":"snake_case_verb","summary":"...","valid_until_unit_order":null}]}]}. '
    "RULES: (1) Include an entry for EVERY input unit_label. "
    "(2) For each slice, extract entities and relations ONLY from that slice's own text — "
    "never leak events or twists from later slices into earlier slices. "
    "(3) If a character appears in slice 1, include them in slice 1 so their introduction "
    "timestamp stays accurate. "
    "(4) When a character matches a known cast name, reuse that exact canonical name. "
    "(5) Return raw JSON only with no markdown fences."
)


def _strip_code_fences(raw: str) -> str:
    return _FENCE_RE.sub("", raw.strip()).strip()


def _normalize_relation_type(raw_type: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9]+", "_", raw_type.strip().lower()).strip("_")
    return cleaned or "related_to"


class LLMGraphExtractor:
    """Uses an LLMProvider to extract and Pydantic-validate graph facts."""

    def __init__(self, llm: LLMProvider) -> None:
        self._llm = llm

    async def extract(
        self,
        title_name: str,
        unit_label: str,
        raw_content: str,
    ) -> ExtractedGraphPayload:
        user_prompt = (
            f"Title: {title_name}\n"
            f"Unit: {unit_label}\n\n"
            f"Text:\n{raw_content}"
        )
        raw_json = await self._llm.generate_text(GRAPH_SYSTEM_PROMPT, user_prompt)
        cleaned = _strip_code_fences(raw_json)
        try:
            validated = ExtractedGraphSchema.model_validate_json(cleaned)
        except ValidationError as exc:
            raise ExternalDependencyError(
                f"LLM graph extraction returned invalid structured JSON: {exc}"
            ) from exc

        return ExtractedGraphPayload(
            entities=tuple(
                ExtractedEntity(
                    name=item.name.strip(),
                    entity_type=item.entity_type,
                    description=item.description.strip(),
                )
                for item in validated.entities
            ),
            relations=tuple(
                ExtractedRelation(
                    source_name=item.source_name.strip(),
                    target_name=item.target_name.strip(),
                    relation_type=_normalize_relation_type(item.relation_type),
                    summary=item.summary.strip(),
                    valid_until_unit_order=item.valid_until_unit_order,
                )
                for item in validated.relations
            ),
        )

    async def extract_timeline(
        self,
        title_name: str,
        slices: Sequence[tuple[str, str]],
        *,
        known_cast: Sequence[str] = (),
    ) -> dict[str, ExtractedGraphPayload]:
        """Extract all chronological checkpoints in a single LLM request."""
        if not slices:
            return {}

        cast_line = (
            f"Known cast names (reuse exact names when matching, only if mentioned): "
            f"{', '.join(known_cast)}\n\n"
            if known_cast
            else ""
        )
        blocks = "\n\n".join(
            f"=== UNIT {label} ===\n{text}" for label, text in slices
        )
        user_prompt = f"Title: {title_name}\n{cast_line}{blocks}"

        raw_json = await self._llm.generate_text(TIMELINE_GRAPH_SYSTEM_PROMPT, user_prompt)
        cleaned = _strip_code_fences(raw_json)
        try:
            validated = BatchedTimelineGraphSchema.model_validate_json(cleaned)
        except ValidationError as exc:
            raise ExternalDependencyError(
                f"LLM batched timeline extraction returned invalid JSON: {exc}"
            ) from exc

        results: dict[str, ExtractedGraphPayload] = {}
        for slice_item in validated.slices:
            label = slice_item.unit_label.strip()
            results[label] = ExtractedGraphPayload(
                entities=tuple(
                    ExtractedEntity(
                        name=ent.name.strip(),
                        entity_type=ent.entity_type,
                        description=ent.description.strip(),
                    )
                    for ent in slice_item.entities
                ),
                relations=tuple(
                    ExtractedRelation(
                        source_name=rel.source_name.strip(),
                        target_name=rel.target_name.strip(),
                        relation_type=_normalize_relation_type(rel.relation_type),
                        summary=rel.summary.strip(),
                        valid_until_unit_order=rel.valid_until_unit_order,
                    )
                    for rel in slice_item.relations
                ),
            )
        return results
