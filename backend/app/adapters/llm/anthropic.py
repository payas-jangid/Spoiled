"""Anthropic Messages API LLM adapter with SSE streaming."""

import json
from collections.abc import AsyncIterator

import httpx

from app.domain.errors import ExternalDependencyError


class AnthropicLLM:
    """Calls Anthropic /v1/messages endpoint via async httpx."""

    def __init__(
        self,
        api_key: str,
        model: str = "claude-3-5-haiku-latest",
        api_url: str = "https://api.anthropic.com/v1/messages",
        timeout_seconds: float = 45.0,
    ) -> None:
        if not api_key:
            raise ExternalDependencyError("LLM_API_KEY is required for Anthropic LLM")
        self._api_url = api_url
        self._api_key = api_key
        self._model = model
        self._timeout_seconds = timeout_seconds

    def _headers(self) -> dict[str, str]:
        return {
            "x-api-key": self._api_key,
            "anthropic-version": "2023-06-01",
            "Content-Type": "application/json",
        }

    def _payload(self, system_prompt: str, user_prompt: str, *, stream: bool) -> dict:
        return {
            "model": self._model,
            "max_tokens": 700,
            "temperature": 0.2,
            "stream": stream,
            "system": system_prompt,
            "messages": [{"role": "user", "content": user_prompt}],
        }

    async def generate_text(self, system_prompt: str, user_prompt: str) -> str:
        payload = self._payload(system_prompt, user_prompt, stream=False)
        try:
            async with httpx.AsyncClient(timeout=self._timeout_seconds) as client:
                response = await client.post(
                    self._api_url,
                    json=payload,
                    headers=self._headers(),
                )
                response.raise_for_status()
                body = response.json()
        except httpx.HTTPError as exc:
            raise ExternalDependencyError(f"Anthropic request failed: {exc}") from exc

        blocks = [block.get("text", "") for block in body.get("content", [])]
        return "".join(blocks)

    async def stream_text(self, system_prompt: str, user_prompt: str) -> AsyncIterator[str]:
        payload = self._payload(system_prompt, user_prompt, stream=True)
        try:
            async with (
                httpx.AsyncClient(timeout=self._timeout_seconds) as client,
                client.stream("POST", self._api_url, json=payload, headers=self._headers()) as resp,
            ):
                resp.raise_for_status()
                async for line in resp.aiter_lines():
                    if not line.startswith("data: "):
                        continue
                    event = json.loads(line[6:].strip())
                    if event.get("type") == "content_block_delta":
                        text = event.get("delta", {}).get("text")
                        if text:
                            yield str(text)
        except httpx.HTTPError as exc:
            raise ExternalDependencyError(f"Anthropic stream failed: {exc}") from exc
