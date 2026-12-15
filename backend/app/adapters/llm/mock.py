"""Deterministic grounded mock LLM for zero-key development and CI."""

import asyncio
import json
import re
from collections.abc import AsyncIterator

_EXCERPT_RE = re.compile(
    r"\[EXCERPT \d+ \| (?P<label>[^\n|\]]+)(?:\s*\|[^\]]*)?\]\n"
    r"(?P<body>.*?)(?=\n\[EXCERPT |\n\nQuestion:|\Z)",
    re.DOTALL,
)
_PROPER_NOUN_RE = re.compile(
    r"\b(?:Dr\.\s+)?[A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,2}\b"
)
_COMMON_STOPWORDS = frozenset(
    {
        "Chapter",
        "Scene",
        "Title",
        "Unit",
        "Text",
        "Inside",
        "When",
        "After",
        "Before",
        "Despite",
        "High",
        "Using",
        "Running",
        "Living",
        "The",
    }
)


def _extract_mock_graph_json(user_prompt: str) -> str:
    text_section = user_prompt.split("Text:\n", maxsplit=1)[-1]
    seen: list[str] = []
    for match in _PROPER_NOUN_RE.finditer(text_section):
        name = match.group(0).strip()
        first_word = name.split()[0]
        if first_word in _COMMON_STOPWORDS or len(name) < 3:
            continue
        if name not in seen:
            seen.append(name)

    entities = [
        {
            "name": name,
            "entity_type": "character",
            "description": f"Appears in unit text ({name}).",
        }
        for name in seen[:6]
    ]
    relations = []
    if len(seen) >= 2:
        relations.append(
            {
                "source_name": seen[0],
                "target_name": seen[1],
                "relation_type": "interacts_with",
                "summary": f"{seen[0]} and {seen[1]} appear together in this segment.",
                "valid_until_unit_order": None,
            }
        )
    return json.dumps({"entities": entities, "relations": relations})


class MockGroundedLLM:
    """Synthesizes concise, citation-tagged answers strictly from prompt excerpts."""

    async def generate_text(self, system_prompt: str, user_prompt: str) -> str:
        if "EXTRACTED_GRAPH_JSON" in system_prompt:
            return _extract_mock_graph_json(user_prompt)

        matches = list(_EXCERPT_RE.finditer(user_prompt))
        if not matches:
            return "No revealed story excerpts match this question yet."

        snippets: list[str] = []
        for match in matches[:3]:
            label = match.group("label").strip()
            body = " ".join(match.group("body").split())
            if len(body) > 220:
                body = f"{body[:217].rstrip()}..."
            snippets.append(f"{body} [{label}]")

        return "Based on the story up to your progress: " + " ".join(snippets)

    async def stream_text(self, system_prompt: str, user_prompt: str) -> AsyncIterator[str]:
        full_text = await self.generate_text(system_prompt, user_prompt)
        words = full_text.split(" ")
        for idx, word in enumerate(words):
            suffix = " " if idx < len(words) - 1 else ""
            yield f"{word}{suffix}"
            await asyncio.sleep(0)
