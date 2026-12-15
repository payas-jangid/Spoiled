"""Deterministic grounded mock LLM for zero-key development and CI."""

import asyncio
import re
from collections.abc import AsyncIterator

_EXCERPT_RE = re.compile(
    r"\[EXCERPT \d+ \| (?P<label>[^\n|\]]+)(?:\s*\|[^\]]*)?\]\n"
    r"(?P<body>.*?)(?=\n\[EXCERPT |\n\nQuestion:|\Z)",
    re.DOTALL,
)


class MockGroundedLLM:
    """Synthesizes concise, citation-tagged answers strictly from prompt excerpts."""

    async def generate_text(self, system_prompt: str, user_prompt: str) -> str:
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
