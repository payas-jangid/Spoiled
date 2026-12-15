"""Pydantic-validated LLM entity and relationship extractor."""

import re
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
