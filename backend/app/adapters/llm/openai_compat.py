"""OpenAI-compatible chat completions LLM adapter with SSE streaming."""

import asyncio
import json
from collections.abc import AsyncIterator

import httpx

from app.domain.errors import ExternalDependencyError

_RETRYABLE_STATUS_CODES = {429, 503, 504}


class OpenAICompatibleLLM:
    """Calls any /v1/chat/completions endpoint (OpenAI, Gemini OpenAI, Groq, Ollama)."""

    def __init__(
        self,
        api_url: str,
        api_key: str,
        model: str,
        timeout_seconds: float = 60.0,
    ) -> None:
        if not api_key:
            raise ExternalDependencyError("LLM_API_KEY is required for OpenAI-compatible LLM")
        self._api_url = api_url
        self._api_key = api_key
        self._model = model
        self._timeout_seconds = timeout_seconds

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }

    def _payload(self, system_prompt: str, user_prompt: str, *, stream: bool) -> dict:
        return {
            "model": self._model,
            "temperature": 0.2,
            "stream": stream,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }

    async def generate_text(self, system_prompt: str, user_prompt: str) -> str:
        payload = self._payload(system_prompt, user_prompt, stream=False)
        last_exc: Exception | None = None
        async with httpx.AsyncClient(timeout=self._timeout_seconds) as client:
            for attempt in range(2):
                try:
                    response = await client.post(
                        self._api_url,
                        json=payload,
                        headers=self._headers(),
                    )
                    if response.status_code in _RETRYABLE_STATUS_CODES and attempt == 0:
                        await asyncio.sleep(1.5)
                        continue
                    response.raise_for_status()
                    body = response.json()
                    return str(body["choices"][0]["message"]["content"])
                except httpx.HTTPError as exc:
                    last_exc = exc
                    if attempt == 0:
                        await asyncio.sleep(1.0)
                        continue
                    break
        raise ExternalDependencyError(f"LLM API request failed: {last_exc}") from last_exc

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
                    raw_data = line[6:].strip()
                    if raw_data == "[DONE]":
                        break
                    chunk = json.loads(raw_data)
                    delta = chunk["choices"][0].get("delta", {})
                    content = delta.get("content")
                    if content:
                        yield str(content)
        except httpx.HTTPError as exc:
            raise ExternalDependencyError(f"LLM streaming request failed: {exc}") from exc
