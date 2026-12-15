"""OpenAI-compatible HTTP embeddings adapter."""

from collections.abc import Sequence

import httpx

from app.domain.errors import ExternalDependencyError


class OpenAICompatibleEmbedder:
    """Calls any /v1/embeddings-compatible HTTP API via async httpx."""

    def __init__(
        self,
        api_url: str,
        api_key: str,
        model: str,
        dimension: int = 384,
        timeout_seconds: float = 30.0,
    ) -> None:
        if not api_key:
            raise ExternalDependencyError("EMBEDDING_API_KEY is required for openai embedder")
        self._api_url = api_url
        self._api_key = api_key
        self._model = model
        self.dimension = dimension
        self._timeout_seconds = timeout_seconds

    async def embed_texts(self, texts: Sequence[str]) -> list[list[float]]:
        if not texts:
            return []

        payload = {
            "model": self._model,
            "input": list(texts),
            "dimensions": self.dimension,
        }
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        try:
            async with httpx.AsyncClient(timeout=self._timeout_seconds) as client:
                response = await client.post(self._api_url, json=payload, headers=headers)
                response.raise_for_status()
                body = response.json()
        except httpx.HTTPError as exc:
            raise ExternalDependencyError(f"Embedding API request failed: {exc}") from exc

        data = sorted(body["data"], key=lambda item: item["index"])
        return [list(item["embedding"]) for item in data]
